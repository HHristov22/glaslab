import io
import json
import os
import shutil
import sys
import zipfile
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, Form, HTTPException, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

import inference
import library
from corpus import decode, identity, normalize, prompts, snapshot
from storage import (
    DATA,
    custom_prompts,
    datasets,
    db,
    jobs,
    ratings,
    recordings,
    versions,
    voices,
)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)
base = DATA / "base"


def uid():
    return uuid4().hex


@app.middleware("http")
async def local(request, call_next):
    origin = request.headers.get("origin")
    if origin and origin not in {
        f"http://{host}:{port}"
        for host in ("127.0.0.1", "localhost")
        for port in (5190, 8010)
    }:
        return Response(status_code=403)
    if request.headers.get("sec-fetch-site") == "cross-site":
        return Response(status_code=403)
    if int(request.headers.get("content-length", "0")) > 32000000:
        return Response(status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation(req, exc):
    return JSONResponse({"detail": "Проверете полетата и разрешените стойности."}, 422)


@app.exception_handler(IntegrityError)
async def duplicate(req, exc):
    return JSONResponse(
        {"detail": "Вече има такъв идентификатор или идентичен запис."}, 409
    )


@app.exception_handler(SQLAlchemyError)
async def unavailable(req, exc):
    return JSONResponse({"detail": "Базата данни не е достъпна."}, 503)


def require(condition, message="Няма такъв запис.", code=404):
    if not condition:
        raise HTTPException(code, message)


def get(c, t, id, lock=False):
    q = select(t).where(t.c.id == id)
    row = c.execute(q.with_for_update() if lock else q).mappings().first()
    require(row)
    return dict(row)


def rows(c, t, *where):
    return [
        dict(r)
        for r in c.execute(select(t).where(*where).order_by(t.c.created)).mappings()
    ]


def progress(id):
    try:
        return json.loads((DATA / "runs" / id / "progress.json").read_text())
    except (OSError, ValueError):
        return {}


def model_file(id):
    return DATA / "runs" / id / "export" / "model.onnx"


def catalog():
    with db.connect() as c:
        return [
            {
                "id": v.id,
                "name": v.name,
                "revision": v.active,
                "path": model_file(v.model_id),
            }
            for v in c.execute(
                select(voices, versions.c.id.label("model_id"))
                .join(
                    versions,
                    (voices.c.active == versions.c.revision)
                    & (voices.c.id == versions.c.voice_id),
                )
                .where(versions.c.approved)
            )
            if model_file(v.model_id).is_file()
        ]


app.include_router(inference.make_router(catalog, os.environ["GLASLAB_KEY"]))


def ready():
    return all(
        (base / f).is_file() for f in ("demo.wav", "model.onnx", "model.onnx.json")
    )


@app.get("/health")
@app.get("/ready")
def health():
    try:
        with db.connect() as c:
            c.execute(select(voices.c.id).limit(1))
        if ready():
            return {"ready": True}
    except SQLAlchemyError:
        pass
    return JSONResponse({"ready": False}, 503)


@app.get("/api/state")
def state():
    with db.connect() as c:
        result = {
            t.name: rows(c, t)
            for t in (voices, recordings, datasets, jobs, versions, ratings)
        }
        for j in result["jobs"]:
            j["progress"] = progress(j["id"])
            if j["error"]:
                j["progress"]["error"] = j["error"]
        return dict(
            result,
            ready=ready(),
            prompts=list(prompts.values()) + rows(c, custom_prompts),
        )


@app.get("/api/demo")
def demo():
    require(ready())
    return FileResponse(base / "demo.wav", media_type="audio/wav")


class Data(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Voice(Data):
    name: str = Field(min_length=1, max_length=80)
    language: Literal["bg"] = "bg"
    origin: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=500)
    avatar: str | None = Field(default=None, max_length=12)


class NewVoice(Voice):
    id: str = Field(pattern="^[a-z][a-z0-9_]{1,39}$")


@app.post("/api/voices")
def create(body: NewVoice):
    with db.begin() as c:
        c.execute(voices.insert().values(**body.model_dump()))
        return get(c, voices, body.id)


@app.patch("/api/voices/{id}")
def edit(id: str, body: Voice):
    with db.begin() as c:
        c.execute(update(voices).where(voices.c.id == id).values(**body.model_dump()))
        return get(c, voices, id)


@app.delete("/api/voices/{id}")
def remove_voice(id: str):
    with db.begin() as c:
        get(c, voices, id, True)
        require(
            not c.scalar(
                select(library.imports.c.id).where(
                    library.imports.c.id == id,
                    library.imports.c.status.in_(("queued", "importing")),
                )
            ),
            "Изчакайте края на импорта.",
            409,
        )
        runs = rows(c, jobs, jobs.c.voice_id == id)
        require(
            all(j["status"] in ("failed", "completed", "stopped") for j in runs),
            "Първо спрете обучението.",
            409,
        )
        paths = [
            DATA / f / r["id"]
            for f, t in [
                ("runs", jobs),
                ("datasets", datasets),
                ("recordings", recordings),
            ]
            for r in rows(c, t, t.c.voice_id == id)
        ]
        c.execute(
            delete(ratings).where(
                ratings.c.revision.in_(
                    select(versions.c.revision).where(versions.c.voice_id == id)
                )
            )
        )
        c.execute(delete(library.imports).where(library.imports.c.id == id))
        c.execute(delete(voices).where(voices.c.id == id))
    for p in paths:
        if p.exists():
            shutil.rmtree(p)
    return {"deleted": True}


class CustomPrompt(Data):
    voice_id: str
    display_text: str = Field(min_length=1, max_length=500)
    spoken_text: str = Field(min_length=1, max_length=500)


@app.post("/api/prompts")
def add_prompt(body: CustomPrompt):
    key = identity(body.spoken_text)
    require(key and "|" not in body.spoken_text, "Проверете текста.", 422)
    reserved = {
        identity(p[k])
        for p in prompts.values()
        for k in ("display_text", "spoken_text")
    }
    require(
        not {key, identity(body.display_text)} & reserved,
        "Тази реплика вече е в основния списък.",
        409,
    )
    with db.begin() as c:
        get(c, voices, body.voice_id, True)
        id = "custom_" + uid()
        c.execute(
            custom_prompts.insert().values(
                id=id, split="train", canonical=key, **body.model_dump()
            )
        )
        return get(c, custom_prompts, id)


def lookup(c, voice_id, prompt_id):
    if prompt_id in prompts:
        return prompts[prompt_id]
    prompt = get(c, custom_prompts, prompt_id)
    require(prompt["voice_id"] == voice_id, "Репликата е на друг глас.", 409)
    return prompt


def transcription(prompt, spoken_text):
    value = normalize(spoken_text)
    require(
        0 < len(value) <= 500 and identity(value) and "|" not in value,
        "Проверете транскрипцията.",
        422,
    )
    return {
        "spoken_text": spoken_text,
        "normalized": value,
        "display_text": prompt["display_text"],
    }


mismatch = "Изговореният текст се различава. Прослушайте и потвърдете."


def accept(c, row):
    require(
        row["metrics"]["high_db"] > -60,
        "Няма достатъчен сигнал. Повторете записа.",
        422,
    )
    c.execute(
        update(recordings)
        .where(
            recordings.c.voice_id == row["voice_id"],
            recordings.c.prompt_id == row["prompt_id"],
        )
        .values(accepted=False)
    )
    c.execute(
        update(recordings).where(recordings.c.id == row["id"]).values(accepted=True)
    )
    return get(c, recordings, row["id"])


@app.post("/api/recordings")
def record(
    file: UploadFile,
    voice_id: str = Form(),
    prompt_id: str = Form(),
    spoken_text: str = Form(),
):
    with db.connect() as c:
        prompt = lookup(c, voice_id, prompt_id)
    fields = transcription(prompt, spoken_text)
    raw = file.file.read(31000001)
    require(len(raw) <= 31000000, "Файлът е твърде голям.", 413)
    try:
        wav, info = decode(raw)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if fields["normalized"] != prompt["spoken_text"]:
        info["issues"].append(mismatch)
    id = uid()
    folder = DATA / "recordings" / id
    with db.begin() as c:
        get(c, voices, voice_id, True)
        c.execute(
            recordings.insert().values(
                id=id,
                voice_id=voice_id,
                prompt_id=prompt_id,
                accepted=False,
                **fields,
                **info,
            )
        )
        folder.mkdir(parents=True)
        (folder / "original").write_bytes(raw)
        (folder / "audio.wav").write_bytes(wav)
        row = get(c, recordings, id)
        return row if info["issues"] else accept(c, row)


class Transcript(Data):
    spoken_text: str


@app.patch("/api/recordings/{id}")
def correct(id: str, body: Transcript):
    with db.begin() as c:
        row = get(c, recordings, id, True)
        prompt = lookup(c, row["voice_id"], row["prompt_id"])
        fields = transcription(prompt, body.spoken_text)
        issues = [i for i in row["issues"] if i != mismatch]
        if fields["normalized"] != prompt["spoken_text"]:
            issues.append(mismatch)
        c.execute(
            update(recordings)
            .where(recordings.c.id == id)
            .values(accepted=False, issues=issues, **fields)
        )
        return get(c, recordings, id)


@app.post("/api/recordings/{id}/accept")
def approve_take(id: str):
    with db.begin() as c:
        row = get(c, recordings, id)
        get(c, voices, row["voice_id"], True)
        return accept(c, get(c, recordings, id, True))


@app.get("/api/recordings/{id}/audio")
def audio(id: str):
    with db.connect() as c:
        get(c, recordings, id)
    return FileResponse(DATA / "recordings" / id / "audio.wav", media_type="audio/wav")


@app.delete("/api/recordings/{id}")
def remove_take(id: str):
    with db.begin() as c:
        row = get(c, recordings, id)
        get(c, voices, row["voice_id"], True)
        require(
            not rows(c, datasets, datasets.c.members.contains([id])),
            "Записът е част от запазен корпус. Изтриването на гласа премахва и версиите.",
            409,
        )
        c.execute(delete(recordings).where(recordings.c.id == id))
    shutil.rmtree(DATA / "recordings" / id)
    return {"deleted": True}


class Owner(Data):
    voice_id: str


@app.post("/api/datasets")
def freeze(body: Owner):
    id = uid()
    folder = DATA / "datasets" / id
    with db.begin() as c:
        voice = get(c, voices, body.voice_id, True)
        selected = rows(
            c, recordings, recordings.c.voice_id == body.voice_id, recordings.c.accepted
        )
        try:
            info = snapshot(folder, DATA / "recordings", selected, voice)
        except ValueError as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(422, str(exc))
        c.execute(datasets.insert().values(id=id, voice_id=body.voice_id, **info))
        return get(c, datasets, id)


class Training(Owner):
    output_name: str = Field(default="", pattern=r"^[a-z0-9_]{0,32}$")
    dataset_id: str
    base: Literal["scratch", "dimitar"]
    device: Literal["cpu", "mps", "cuda"]
    epochs: int = Field(ge=1, le=5000)
    batch_size: int = Field(ge=1, le=32)


@app.post("/api/jobs")
def enqueue(body: Training):
    with db.begin() as c:
        return queue_training(c, body)


def queue_training(c, body):
    get(c, voices, body.voice_id, True)
    d = get(c, datasets, body.dataset_id)
    require(d["voice_id"] == body.voice_id, "Корпусът принадлежи на друг глас.", 409)
    require(
        body.base != "dimitar" or (base / "base.ckpt").exists(),
        "Липсва базовият checkpoint. Изпълнете подготовката на Piper.",
        409,
    )
    id = (body.output_name + "-" if body.output_name else "") + uid()
    folder = DATA / "runs" / id
    folder.mkdir(parents=True)
    config = dict(
        **body.model_dump(),
        dataset=str(DATA / "datasets" / body.dataset_id),
        manifest_sha256=d["digest"],
    )
    (folder / "config.json").write_text(json.dumps(config, indent=2))
    c.execute(
        jobs.insert().values(
            id=id, **body.model_dump(exclude={"output_name"}), status="queued"
        )
    )
    return get(c, jobs, id)


@app.post("/api/jobs/{id}/{action}")
def control(id: str, action: Literal["stop", "resume"]):
    with db.begin() as c:
        j = get(c, jobs, id, True)
        signal = DATA / "runs" / id / "STOP"
        if action == "stop":
            require(j["status"] in ("running", "queued"), "Сесията не работи.", 409)
            status = "stopping" if j["status"] == "running" else "stopped"
            signal.touch()
        else:
            require(j["status"] in ("stopped", "failed"), "Сесията не е спряна.", 409)
            signal.unlink(missing_ok=True)
            status = "queued"
        c.execute(
            update(jobs)
            .where(jobs.c.id == id)
            .values(status=status, attempts=0, error=None)
        )
        return get(c, jobs, id)


def version(c, revision):
    r = (
        c.execute(select(versions).where(versions.c.revision == revision))
        .mappings()
        .first()
    )
    require(r, "Няма такава версия.")
    require(model_file(r["id"]).is_file(), "Липсва моделът.", 503)
    return r


def resolve(revision):
    if revision == "dimitar":
        return base / "model.onnx"
    with db.connect() as c:
        return model_file(version(c, revision)["id"])


class Preview(Data):
    effect: bool = False
    revision: str
    text: str = Field(min_length=1, max_length=400)


class Trial(Data):
    revision: str
    prompt_id: str


def evaluation(id):
    require(
        id in prompts and prompts[id]["split"] != "train",
        "Изберете оценъчна реплика.",
        422,
    )
    return prompts[id]["spoken_text"]


@app.post("/api/preview")
def preview(body: Preview):
    try:
        inference.plain_text(body.text)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    audio = inference.synth(resolve(body.revision), body.text)
    if body.effect:
        with db.connect() as c:
            profile = library.PROFILES.get(version(c, body.revision)["voice_id"])
        require(profile and profile.pitch != 1, "Няма ефект за този глас.", 422)
        audio, _ = library.character_effect(audio, profile)
    return Response(audio, media_type="audio/wav")


@app.post("/api/compare")
def compare(body: Trial):
    wav, ms, rtf = inference.comparison(
        resolve(body.revision), evaluation(body.prompt_id)
    )
    return Response(
        wav,
        media_type="audio/wav",
        headers={"X-Latency-Ms": str(ms), "X-RTF": str(rtf)},
    )


Score = Annotated[int, Field(ge=1, le=5)]


class Rating(Trial):
    naturalness: Score
    similarity: Score
    stress: Score
    clarity: Score


@app.post("/api/ratings")
def rate(body: Rating):
    evaluation(body.prompt_id)
    resolve(body.revision)
    with db.begin() as c:
        c.execute(ratings.insert().values(id=uid(), **body.model_dump()))
    return {"saved": True}


@app.post("/api/versions/{revision}/{action}")
def release(revision: str, action: Literal["approve", "activate"]):
    with db.begin() as c:
        r = version(c, revision)
        get(c, voices, r["voice_id"], True)
        if action == "approve":
            c.execute(
                update(versions).where(versions.c.id == r["id"]).values(approved=True)
            )
        else:
            require(r["approved"], "Първо одобрете версията след прослушване.", 409)
            c.execute(
                update(voices)
                .where(voices.c.id == r["voice_id"])
                .values(active=revision)
            )
        return get(c, versions, r["id"])


@app.post("/api/voices/{id}/deactivate")
def deactivate(id: str):
    with db.begin() as c:
        c.execute(update(voices).where(voices.c.id == id).values(active=None))
        return get(c, voices, id)


@app.get("/api/versions/{revision}/download")
def download(revision: str):
    with db.connect() as c:
        folder = model_file(version(c, revision)["id"]).parent
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name in ("model.onnx", "model.onnx.json", "manifest.json"):
            archive.write(folder / name, name)
    return Response(
        output.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{revision}.zip"'},
    )


@app.get("/api/datasets/{id}/download")
def download_dataset(id: str):
    from tempfile import TemporaryFile

    from fastapi.responses import StreamingResponse

    from worker import verify_dataset

    with db.connect() as c:
        dataset = get(c, datasets, id)
    folder = DATA / "datasets" / id
    try:
        verify_dataset(folder, dataset["digest"])
    except (OSError, ValueError, KeyError):
        raise HTTPException(409, "Нарушена цялост на корпуса.") from None

    def chunks():
        with TemporaryFile(dir=DATA) as stream:
            with zipfile.ZipFile(stream, "w") as archive:
                for name in (
                    "metadata.csv",
                    "validation.csv",
                    "test.csv",
                    "manifest.json",
                ):
                    archive.write(folder / name, name)
                for member in dataset["members"]:
                    path = "wav/" + member + ".wav"
                    archive.write(folder / path, path)
            stream.seek(0)
            while chunk := stream.read(1024 * 1024):
                yield chunk

    return StreamingResponse(
        chunks(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="glaslab-{id}.zip"'},
    )


class LibraryStart(Data):
    limit: int | None = Field(default=None, ge=8, le=192, strict=True)
    ids: list[str] = Field(min_length=1, max_length=12)


@app.get("/api/library")
def library_state():
    return library.catalog(sys.modules[__name__])


@app.post("/api/library/start", status_code=202)
def start_library(body: LibraryStart):
    return library.submit(sys.modules[__name__], body.ids, body.limit)


@app.get("/api/library/{id}/sample")
def library_audio(id: str, revision: str, effect: bool = False):
    require(id in library.PROFILES)
    with db.connect() as c:
        r = version(c, revision)
        require(r["voice_id"] == id)
        folder = model_file(r["id"]).parent.parent
    path = folder / "sample.wav"
    if not path.exists():
        wav, _, _ = inference.comparison(
            folder / "export/model.onnx", evaluation("bg015")
        )
        tmp = folder / (uid() + ".tmp")
        tmp.write_bytes(wav)
        tmp.replace(path)
    if effect:
        profile = library.PROFILES[id]
        require(profile.pitch != 1, "Няма ефект за този глас.", 422)
        styled = folder / "sample-styled.wav"
        if not styled.exists():
            audio, _ = library.character_effect(path.read_bytes(), profile)
            tmp = folder / (uid() + ".tmp")
            tmp.write_bytes(audio)
            tmp.replace(styled)
        path = styled
    return FileResponse(path, media_type="audio/wav")
