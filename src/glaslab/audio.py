import subprocess

import numpy as np
from imageio_ffmpeg import get_ffmpeg_exe

from .schemas import Speech

MEDIA = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "opus": "audio/ogg",
    "pcm": "application/octet-stream",
}


def encode(raw, fmt):
    if fmt == "pcm":
        return raw
    if fmt == "wav":
        import io
        import wave

        buf = io.BytesIO()
        with wave.open(buf, "wb") as f:
            f.setparams((1, 2, 24000, 0, "NONE", ""))
            f.writeframes(raw)
        return buf.getvalue()
    opts = (
        ["-c:a", "libmp3lame", "-write_xing", "0", "-id3v2_version", "0", "-f", "mp3"]
        if fmt == "mp3"
        else ["-c:a", "libopus", "-f", "opus"]
    )
    return ffmpeg(raw, 24000, "s16le", ["-b:a", "96k", *opts])


def ffmpeg(data, rate, kind, opts):
    return subprocess.run(
        [
            get_ffmpeg_exe(),
            "-v",
            "error",
            "-nostdin",
            "-f",
            kind,
            "-ar",
            str(rate),
            "-ac",
            "1",
            "-i",
            "pipe:0",
            *opts,
            "pipe:1",
        ],
        input=data,
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout


def lively_phrase(data: np.ndarray, rate: int) -> np.ndarray:
    """Keep short edges for consonants and a gentle pitch rise into the rhyme."""
    samples = data.reshape(-1)
    active = np.flatnonzero(np.abs(samples) > 0.006)
    if not active.size:
        raise ValueError("silent phrase")
    start = max(0, active[0] - int(0.055 * rate))
    end = min(len(samples), active[-1] + int(0.095 * rate))
    samples = samples[start:end]
    peak = np.max(np.abs(samples))
    samples = samples * min(1.75, 0.85 / peak)
    # A smooth intonation arc, with the original duration preserved.
    t = np.linspace(0, 1, len(samples))
    positions = np.cumsum(1 + 0.046 * np.sin(2 * np.pi * (t - 0.48)))
    positions -= positions[0]
    positions *= (len(samples) - 1) / max(1, positions[-1])
    return np.interp(positions, np.arange(len(samples)), samples).astype(np.float32)


def process(data: np.ndarray, rate: int, pause: int, req: Speech) -> bytes:
    if not data.size or not np.isfinite(data).all():
        raise RuntimeError("empty audio")
    factor = 2 ** (req.pitch / 12)
    speed = req.speed / factor
    effects = [f"asetrate={round(rate * factor)}", "aresample=24000"]
    if abs(speed - 1) > 1e-6:
        effects.extend([f"atempo={speed**0.5}"] * 2)
    if req.voice == "ivo":
        effects.extend(["treble=f=6200:g=-1.3", "alimiter=limit=0.87:level=0:latency=1"])
    effects.append(f"volume={req.volume_db}dB")
    raw = ffmpeg(
        data.astype("<f4").tobytes(),
        rate,
        "f32le",
        ["-af", ",".join(effects), "-f", "s16le"],
    )
    if not raw:
        raise RuntimeError("empty audio")
    return bytes(48 * pause) + raw
