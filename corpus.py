import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import unicodedata
import wave

import numpy as np

from storage import ROOT

with (ROOT / "prompts.csv").open() as f:
    prompts = {p["id"]: p for p in csv.DictReader(f)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def identity(text):
    return re.sub(r"[\W_]", "", normalize(text).casefold())


held_out = {
    identity(p[k])
    for p in prompts.values()
    if p["split"] != "train"
    for k in ("display_text", "spoken_text")
}


def decode(raw):
    kind = next(
        (
            name
            for sig, name in [
                (b"RIFF", "wav"),
                (b"\x1aE\xdf\xa3", "matroska"),
                (b"OggS", "ogg"),
                (b"fLaC", "flac"),
            ]
            if raw.startswith(sig)
        ),
        None,
    )
    if raw[4:8] == b"ftyp":
        kind = "mov"
    if not kind:
        raise ValueError("Непознат формат. Изберете WAV или запис от браузъра.")
    try:
        pcm = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-nostdin",
                "-protocol_whitelist",
                "pipe",
                "-f",
                kind,
                "-i",
                "pipe:0",
                "-vn",
                "-t",
                "61",
                "-ac",
                "1",
                "-ar",
                "22050",
                "-f",
                "s16le",
                "pipe:1",
            ],
            input=raw,
            timeout=15,
            check=True,
            capture_output=True,
        ).stdout
    except subprocess.SubprocessError:
        raise ValueError("Повреден или непълен аудиофайл.") from None
    samples = np.frombuffer(pcm, dtype="<i2").astype(float) / 32768
    seconds = len(samples) / 22050
    if not 0.1 <= seconds <= 60:
        raise ValueError("Нужен е запис между 0,1 и 60 секунди.")
    frames = samples[: len(samples) // 441 * 441].reshape(-1, 441)
    levels = 10 * np.log10(1e-12 + np.mean(frames**2, axis=1))
    floor, high = np.percentile(levels, [10, 95])
    peak = np.max(abs(samples))
    issues = []
    if seconds < 1 or seconds > 18:
        issues.append("Запишете между 1 и 18 секунди.")
    if high < -42:
        issues.append("Тишина или слаб сигнал. Приближете микрофона.")
    if (abs(samples) >= 0.999).sum() >= 3:
        issues.append("Изрязани върхове. Намалете усилването.")
    if floor > -37 and high - floor < 20:
        issues.append("Възможен фонов шум. Оставете кратки паузи в началото и края.")
    output = io.BytesIO()
    with wave.open(output, "wb") as w:
        w.setparams((1, 2, 22050, 0, "NONE", "NONE"))
        w.writeframes(pcm)
    return output.getvalue(), {
        "format": kind,
        "duration": seconds,
        "original_hash": digest(raw),
        "digest": digest(pcm),
        "issues": issues,
        "metrics": {
            "peak": float(peak),
            "floor_db": float(floor),
            "high_db": float(high),
        },
    }


def snapshot(folder, source, rows, voice):
    records = []
    seen = set()
    for row in rows:
        prompt = (
            {"split": "train"}
            if row["prompt_id"].startswith("custom_")
            else prompts[row["prompt_id"]]
        )
        key = identity(row["normalized"])
        if key in seen or (prompt["split"] == "train" and key in held_out):
            raise ValueError(
                "Повтарящ се или оценъчен текст. Проверете транскрипциите."
            )
        seen.add(key)
        records.append(
            dict(row, split=prompt["split"], created=row["created"].isoformat())
        )
    train = [r for r in records if r["split"] == "train"]
    if not train:
        raise ValueError("Първо приемете тренировъчни записи.")
    (folder / "wav").mkdir(parents=True)
    for r in records:
        src = source / r["id"] / "audio.wav"
        dst = folder / "wav" / (r["id"] + ".wav")
        shutil.copyfile(src, dst)
        with wave.open(str(dst)) as wav:
            if digest(wav.readframes(wav.getnframes())) != r["digest"]:
                raise ValueError("Променен аудиофайл. Проверете оригинала.")
        r["sha256"] = digest(dst.read_bytes())
    for split, name in [
        ("train", "metadata"),
        ("validation", "validation"),
        ("test", "test"),
    ]:
        (folder / (name + ".csv")).write_text(
            "".join(
                f"{r['id']}|{r['normalized']}\n" for r in records if r["split"] == split
            )
        )
    manifest = json.dumps(
        {
            "voice": voice["id"],
            "origin": voice["origin"],
            "records": records,
            "metadata_sha256": digest((folder / "metadata.csv").read_bytes()),
        },
        ensure_ascii=False,
        indent=2,
    )
    (folder / "manifest.json").write_text(manifest)
    return {
        "count": len(train),
        "digest": digest(manifest.encode()),
        "members": [r["id"] for r in records],
    }
