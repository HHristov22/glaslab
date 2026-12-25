import asyncio
import os
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from .audio import MEDIA, encode
from .engine import Engines
from .jobs import clean, expire, run_batch
from .schemas import AudioRequest, Batch, Speech, VoiceInfo
from .voices import LOOKUP, MODEL_NAMES, VOICES


def audio(data, fmt):
    return Response(
        data,
        media_type=MEDIA[fmt],
        headers={"Cache-Control": "no-store", "X-Sample-Rate": "24000"}
        if fmt != "opus"
        else {"Cache-Control": "no-store"},
    )


def create_app(factory=Engines, *, hosted=False, rate_limit=20):
    jobs = {}
    tasks = set()
    local_key = "" if hosted else os.getenv("GLASLAB_API_KEY", "")
    recent = deque()

    @asynccontextmanager
    async def lifespan(app):
        app.state.engine = factory()
        if isinstance(app.state.engine, Engines):
            for name in MODEL_NAMES:
                app.state.engine.load(name)
        cleaner = asyncio.create_task(clean(jobs))
        try:
            yield
        finally:
            cleaner.cancel()
            with suppress(asyncio.CancelledError):
                await cleaner
            if tasks:
                await asyncio.gather(*tasks)
            jobs.clear()

    api = FastAPI(title="GlasLab", version="1.0", docs_url=None, redoc_url=None, lifespan=lifespan)

    @api.middleware("http")
    async def check_request(request: Request, call_next):
        if local_key and request.url.path != "/health":
            supplied = request.headers.get("authorization", "").encode()
            if not secrets.compare_digest(supplied, ("Bearer " + local_key).encode()):
                return JSONResponse(
                    {"detail": "Invalid API key."}, 401, headers={"WWW-Authenticate": "Bearer"}
                )
        if hosted and request.method == "POST":
            raw = request.headers.get("content-length", "")
            if not raw.isascii() or not raw.isdigit() or "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "A Content-Length header is required."}, 411)
            if len(raw) > 6 or int(raw) > 524288:
                return JSONResponse({"detail": "The request body exceeds 512 KiB."}, 413)
            now = time.monotonic()
            while recent and recent[0] <= now - 60:
                recent.popleft()
            if len(recent) >= rate_limit:
                return JSONResponse(
                    {"detail": "Speech synthesis rate limit reached."},
                    429,
                    headers={"Retry-After": str(int(60 - now + recent[0]) + 1)},
                )
            recent.append(now)
        return await call_next(request)

    @api.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid request parameters."}, 422)

    def prepare(req):
        try:
            parts = api.state.engine.prepare(req)
            if not parts:
                raise ValueError("empty text")
            return parts
        except (ValueError, TypeError, IndexError):
            raise HTTPException(422, "Unable to process the supplied text.") from None

    @api.get("/health")
    def health():
        return {"status": "ok", "voices": len(VOICES), "models": len(MODEL_NAMES)}

    @api.get("/v1/voices", response_model=list[VoiceInfo])
    def voices():
        return [
            {
                "id": v.id,
                "name": v.name,
                "gender": v.gender,
                "language": "bg",
                "sample": f"/v1/voices/{v.id}/sample",
            }
            for v in VOICES
        ]

    @api.post("/v1/speech")
    def speech(req: Speech):
        parts = prepare(req)
        try:
            return audio(api.state.engine.render(req, parts), req.format)
        except ValueError:
            raise HTTPException(422, "Invalid text or recording longer than 10 minutes.") from None
        except Exception:
            raise HTTPException(500, "Speech synthesis failed.") from None

    @api.get("/v1/voices/{voice}/sample")
    def sample(voice: str):
        if voice not in LOOKUP:
            raise HTTPException(404, "Voice not found.")
        return FileResponse(
            Path(__file__).with_name("samples") / f"{voice}.mp3",
            media_type=MEDIA["mp3"],
            headers={"X-Sample-Rate": "24000"},
        )

    @api.post("/v1/audio/speech")
    def compatible(req: AudioRequest):
        try:
            params = Speech(
                voice=req.voice,
                text=req.input,
                format=req.response_format,
                speed=req.speed,
            )
        except ValueError:
            raise HTTPException(422, "Invalid request.") from None
        return speech(params)

    @api.post("/v1/speech/stream")
    def stream(req: Speech):
        if req.format not in ("pcm", "mp3"):
            raise HTTPException(422, "Streaming supports only mp3 and pcm.")
        parts = prepare(req)

        def generate():
            for part in parts:
                try:
                    yield encode(api.state.engine.chunk(req, part), req.format)
                except Exception:
                    raise RuntimeError("Speech stream failed") from None

        iterator = generate()
        try:
            first = next(iterator)
        except Exception:
            raise HTTPException(500, "Speech synthesis failed.") from None

        def body():
            yield first
            yield from iterator

        return StreamingResponse(
            body(),
            media_type=MEDIA[req.format],
            headers={
                "Cache-Control": "no-store",
                "X-Sample-Rate": "24000",
                "X-Accel-Buffering": "no",
            },
        )

    @api.post("/v1/batch", status_code=202)
    async def batch(req: Batch):
        expire(jobs)
        if len(jobs) >= 8:
            raise HTTPException(429, "Job queue is full.")
        work = [(r, prepare(r)) for r in req.items]
        token = secrets.token_urlsafe(18)
        job = jobs[token] = {
            "state": "queued",
            "total": len(work),
            "files": [],
        }
        if hosted:
            # Request-based CPU can stop immediately after sending the response.
            await run_batch(api.state.engine, job, work)
        else:
            task = asyncio.create_task(run_batch(api.state.engine, job, work))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return {"id": token, "status_url": f"/v1/jobs/{token}"}

    def find_job(token):
        expire(jobs)
        if token not in jobs:
            raise HTTPException(404, "Job not found.")
        return jobs[token]

    @api.get("/v1/jobs/{token}")
    async def status(token: str):
        job = find_job(token)
        return {
            "id": token,
            "status": job["state"],
            "total": job["total"],
            "completed": len(job["files"]),
            "results": [f"/v1/jobs/{token}/audio/{i}" for i in range(len(job["files"]))]
            if job["state"] == "done"
            else [],
        }

    @api.get("/v1/jobs/{token}/audio/{index}")
    async def result(token: str, index: int):
        job = find_job(token)
        if job["state"] != "done":
            raise HTTPException(409, "Job results are unavailable.")
        if not 0 <= index < len(job["files"]):
            raise HTTPException(404, "Recording not found.")
        return audio(*job["files"][index])

    @api.delete("/v1/jobs/{token}", status_code=204)
    async def delete(token: str):
        if find_job(token)["state"] in ("running", "queued"):
            raise HTTPException(409, "The job is still queued or running.")
        del jobs[token]
        return Response(status_code=204)

    return api


app = create_app()
