"""Local Piper CPU synthesis, verified Dimitar bootstrap, and integration API."""

import hashlib
import io
import json
import logging
import secrets
import subprocess
import threading
import time
import wave
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
import numpy as np
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from piper_tts import PiperVoice, SynthesisConfig
from pydantic import BaseModel, ConfigDict, Field, field_validator

# Piper debug logging includes the plaintext input.
logging.getLogger("piper_tts").setLevel(logging.WARNING)
BASE = Path(__file__).resolve().parent / "private" / "base"
REVISION = "6f75de497640247e030d7607ac2a5fe335b6f8e9"
SOURCE = f"https://huggingface.co/rhasspy/piper-voices/resolve/{REVISION}/bg/bg_BG/dimitar/medium"
FILES = {
    "model.onnx": (
        "bg_BG-dimitar-medium.onnx",
        63221984,
        "2305bc55def71c799fbfc866d15415f57a3465097b7bf9be41a14a26574ad6f3",
    ),
    "model.onnx.json": (
        "bg_BG-dimitar-medium.onnx.json",
        6107,
        "5e604812cfc68864643ae2b76bdfaea24142afb21f1830f099f2362a3280d514",
    ),
    "ONNX_MODEL_CARD": (
        "MODEL_CARD",
        425,
        "88fd2a9181a24bb4dbd21b76e2f8aad9eafb43fd1d78cd1ef4a5bbd0ac2eb6f8",
    ),
}
_LOCK = threading.RLock()


def verify(path: Path, size: int, digest: str):
    with path.open("rb") as stream:
        if (
            path.stat().st_size != size
            or hashlib.file_digest(stream, "sha256").hexdigest() != digest
        ):
            raise ValueError(f"Unexpected size or SHA-256 for {path.name}")


def install_base():
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, (remote, size, digest) in FILES.items():
        dest = BASE / name
        if dest.exists():
            verify(dest, size, digest)
            continue
        with NamedTemporaryFile(dir=BASE) as output:
            with httpx.stream(
                "GET", f"{SOURCE}/{remote}", follow_redirects=True, timeout=90
            ) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    output.write(chunk)
                    if output.tell() > size:
                        raise ValueError("Oversized download")
            output.flush()
            verify(Path(output.name), size, digest)
            dest.hardlink_to(output.name)  # Atomic, never replace an existing model.


@lru_cache(maxsize=2)
def _load(model: Path, model_time: int, config_time: int) -> PiperVoice:
    if model == BASE / "model.onnx":
        for name in ("model.onnx", "model.onnx.json"):
            verify(BASE / name, *FILES[name][1:])
    else:
        manifest = json.loads((model.parent / "manifest.json").read_text())
        for name in ("model.onnx", "model.onnx.json"):
            asset = model.parent / name
            verify(asset, asset.stat().st_size, manifest["files"][name])
    config = json.loads(Path(str(model) + ".json").read_text())
    if (
        config["num_speakers"] != 1
        or config["audio"]["sample_rate"] != 22050
        or config["phoneme_type"] != "espeak"
        or config["espeak"]["voice"] != "bg"
    ):
        raise ValueError("Expected Bulgarian single-speaker 22050 Hz Piper model")
    return PiperVoice.load(str(model), use_cuda=False)


def _voice(path):
    model = Path(path).resolve(strict=True)
    return _load(
        model, model.stat().st_ctime_ns, Path(str(model) + ".json").stat().st_ctime_ns
    )


def _wave(pcm: bytes, rate: int) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        stream.writeframes(pcm)
    return output.getvalue()


def _pcm(data: bytes):
    with wave.open(io.BytesIO(data), "rb") as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (
            1,
            2,
            22050,
        ):
            raise ValueError("Unexpected output format")
        samples = np.frombuffer(
            stream.readframes(stream.getnframes()), dtype="<i2"
        ).astype(float)
    if not samples.size or not samples.any():
        raise ValueError("No audio signal")
    return samples


def plain_text(text: str):
    if (
        not text.strip()
        or len(text) > 400
        or any(c in text for c in "<>[]{}")
        or any(ord(c) < 32 and c not in "\r\n\t" for c in text)
    ):
        raise ValueError("Използвайте обикновен текст до 400 знака без тагове.")
    return text


def synth(path, text: str, speed: float = 1.0) -> bytes:
    plain_text(text)
    if not 0.8 <= speed <= 1.2:
        raise ValueError("Invalid speed")
    with _LOCK:
        speaker = _voice(path)
        config = SynthesisConfig(length_scale=speaker.config.length_scale / speed)
        output = io.BytesIO()
        with wave.open(output, "wb") as stream:
            speaker.synthesize_wav(text, stream, syn_config=config)
        result = output.getvalue()
        _pcm(result)
        return result


def comparison(path, text: str) -> tuple[bytes, float, float]:
    start = time.perf_counter()
    wav = synth(path, text)
    elapsed = time.perf_counter() - start
    samples = _pcm(wav)
    # Match integrated RMS to -23 dBFS, limiting peaks to 95% of full scale.
    gain = min(
        10 ** (-23 / 20) / np.sqrt(np.mean(samples**2)), 0.95 / np.max(np.abs(samples))
    )
    pcm = np.rint(samples * gain * 32767).astype("<i2").tobytes()
    return _wave(pcm, 22050), elapsed * 1000, elapsed * 22050 / samples.size


def _resample(wav: bytes):
    result = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "wav",
            "-i",
            "pipe:0",
            "-ar",
            "24000",
            "-ac",
            "1",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=wav,
        capture_output=True,
        timeout=30,
        check=True,
    )
    if not result.stdout:
        raise ValueError("Empty conversion")
    return _wave(result.stdout, 24000)


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=400)
    voice: str = Field(min_length=1, max_length=128)
    revision: str | None = Field(default=None, min_length=1, max_length=200)
    speed: float = Field(default=1, ge=0.8, le=1.2)
    melody: float = Field(
        default=1, ge=0.7, le=1.5, description="Поддържа се само стойност 1.0."
    )

    _check = field_validator("text")(plain_text)

    @field_validator("melody")
    @classmethod
    def neutral_melody(cls, value: float):
        if value != 1.0:
            raise ValueError("Piper поддържа само melody=1.0.")
        return value


def make_router(catalog, key: str) -> APIRouter:
    def authenticate(x_api_key: str = Header(default="")):
        if not key or not secrets.compare_digest(x_api_key.encode(), key.encode()):
            raise HTTPException(401, "Невалиден API ключ.")

    router = APIRouter(prefix="/v1", dependencies=[Depends(authenticate)])

    @router.get("/voices")
    def voices():
        return {
            "voices": [
                {k: row[k] for k in ("id", "name", "revision")} for row in catalog()
            ]
        }

    @router.post("/tts")
    def tts(request: SpeechRequest):
        voice = next((v for v in catalog() if v["id"] == request.voice), None)
        if request.revision and (not voice or voice["revision"] != request.revision):
            raise HTTPException(409, "Заявената версия не е активна.")
        if not voice:
            raise HTTPException(503, "Гласът не е наличен.")
        if not _LOCK.acquire(blocking=False):
            raise HTTPException(
                429, "Синтезаторът е зает.", headers={"Retry-After": "1"}
            )
        try:
            wav = _resample(synth(voice["path"], request.text, request.speed))
        except Exception:  # noqa: BLE001 - never expose native runtime errors or input
            raise HTTPException(503, "Моделът или синтезаторът е недостъпен.") from None
        finally:
            _LOCK.release()
        return Response(
            wav,
            media_type="audio/wav",
            headers={
                "X-Model-Revision": voice["revision"],
                "Cache-Control": "private, no-store",
            },
        )

    return router


if __name__ == "__main__":
    install_base()
    path = BASE / "model.onnx"
    text = "Добре дошли в Глас Лаб! Днес проверяваме как звучи българската реч."
    phonemes = _voice(path).phonemize(text)
    if not any(phonemes):
        raise RuntimeError("Empty phonemes")
    audio, latency, rtf = comparison(path, text)
    samples = _pcm(audio)
    (BASE / "demo.wav").write_bytes(audio)
    print(
        json.dumps(
            {
                "revision": REVISION,
                "phonemes": sum(map(len, phonemes)),
                "seconds": samples.size / 22050,
                "rate": 22050,
                "peak": np.max(np.abs(samples)),
                "latency_ms": latency,
                "rtf": rtf,
            }
        )
    )
