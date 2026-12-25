"""Install a reproducible subset of the public OHF Bulgarian recording corpus."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from corpus import decode, identity, normalize, prompts

SOURCE = "https://github.com/OHF-Voice/voice-datasets/releases/download/v1.0.0/bg_BG-dimitar.zip"
SHA = "cec645d5d92235560f145b1a9bf97a61219412658369d7b962fd2f7625670324"
VOICE = "dimitar_bg"
ORIGIN = "OHF-Voice / Nabu Casa · CC0 · " + SOURCE
ARCHIVE = ROOT / "private/sources/dimitar.zip"


def verify():
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    file = ARCHIVE if ARCHIVE.exists() else ARCHIVE.with_suffix(".part")
    if not ARCHIVE.exists():
        subprocess.run(
            ["curl", "-fsSL", "--retry", "3", "-o", file, SOURCE], check=True
        )
    with file.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            raise ValueError("Unexpected Dimitar archive")
    if file != ARCHIVE:
        file.rename(ARCHIVE)


def install(client, limit):
    def post(path, **kwargs):
        return client.post(path, **kwargs).raise_for_status().json()

    state = client.get("/state").raise_for_status().json()
    voice = next((v for v in state["voices"] if v["id"] == VOICE), None)
    if voice and voice["origin"] != ORIGIN:
        raise ValueError("Reserved voice identifier already used")
    if not voice:
        post(
            "/voices",
            json=dict(
                id=VOICE,
                name="Димитър · CC0",
                description="Български мъжки глас от публичния корпус на OHF-Voice.",
                origin=ORIGIN,
            ),
        )
    known = {
        identity(p["spoken_text"]): p["id"]
        for p in state["prompts"]
        if p.get("voice_id") == VOICE
    }
    records = [r for r in state["recordings"] if r["voice_id"] == VOICE]
    occupied = {r["prompt_id"] for r in records}
    hashes = {r["digest"] for r in records}
    count = sum(r["accepted"] for r in records)
    reserved = {
        identity(p[k])
        for p in prompts.values()
        for k in ("spoken_text", "display_text")
    }
    with zipfile.ZipFile(ARCHIVE) as z:
        names = set(z.namelist())
        pairs = sorted(
            n for n in names if n.endswith(".webm") and n[:-5] + ".txt" in names
        )
        for name in pairs:
            if count >= limit:
                break
            text = normalize(z.read(name[:-5] + ".txt").decode("utf-8-sig"))
            key = identity(text)
            if (
                not 22 <= len(text) <= 105
                or re.search(r"[^А-Яа-яѝЍ .,!?—–„“\-]", text)
                or key in reserved
                or known.get(key) in occupied
            ):
                continue
            raw = z.read(name)
            try:
                _, info = decode(raw)
            except ValueError:
                continue
            if (
                info["issues"]
                or info["digest"] in hashes
                or not 2 <= info["duration"] <= 9
            ):
                continue
            pid = known.get(key)
            if not pid:
                pid = post(
                    "/prompts",
                    json=dict(voice_id=VOICE, display_text=text, spoken_text=text),
                )["id"]
                known[key] = pid
            row = post(
                "/recordings",
                data=dict(voice_id=VOICE, prompt_id=pid, spoken_text=text),
                files={"file": ("clip.webm", raw, "audio/webm")},
            )
            with ARCHIVE.with_suffix(".jsonl").open("a") as out:
                print(
                    json.dumps(
                        dict(
                            source=name,
                            recording=row["id"],
                            sha256=row["original_hash"],
                        )
                    ),
                    file=out,
                )
            hashes.add(info["digest"])
            occupied.add(pid)
            count += int(row["accepted"])
    print(json.dumps(dict(pairs=len(pairs), accepted=count)))
    if count < limit:
        raise ValueError("Too few matching recordings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=32)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("Positive limit required")
    verify()
    with httpx.Client(
        base_url="http://127.0.0.1:8010/api", trust_env=False, timeout=60
    ) as client:
        install(client, args.limit)
