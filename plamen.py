"""Private cache and single-speaker iterator for the public Radi Totev / Plamen Sivov corpus."""

import hashlib
import re
import tempfile
from pathlib import Path

import duckdb
import httpx

from corpus import decode, identity, normalize, prompts

REVISION = "91ff0ef09c01b3dbe03f4bd2bb54b3dc70c2d9af"
REPO = "https://huggingface.co/datasets/raditotev/bg-audiobooks-tts"
URL = f"{REPO}/blob/{REVISION}/README.md"
SHARD = "data/train-00000-of-00014.parquet"
SOURCE = f"{REPO}/resolve/{REVISION}/{SHARD}"
SIZE = 165033867
SHA = "20c341af8f8517b1c7b2726d38a099aa96e14dcf9a9b48016581c77fb3265b4d"
CACHE = Path(__file__).resolve().parent / "private/sources/plamen" / Path(SHARD).name


def verify(path: Path):
    with path.open("rb") as stream:
        if (
            path.stat().st_size != SIZE
            or hashlib.file_digest(stream, "sha256").hexdigest() != SHA
        ):
            raise ValueError("Invalid Plamen Sivov audio shard")


def fetch():
    if CACHE.exists():
        verify(CACHE)
        return
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CACHE.parent) as output:
        with httpx.stream("GET", SOURCE, timeout=90, follow_redirects=True) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if output.tell() + len(chunk) > SIZE:
                    raise ValueError("Unexpected Plamen archive size")
                output.write(chunk)
        output.flush()
        verify(Path(output.name))
        try:
            CACHE.hardlink_to(output.name)
        except FileExistsError:
            verify(CACHE)


def iter_clips():
    """Yield the original embedded WAVs in source order after conservative checks."""
    fetch()
    seen = {
        identity(p[key])
        for p in prompts.values()
        for key in ("spoken_text", "display_text")
    }
    hashes = set()
    with duckdb.connect(config={"threads": 1}) as reader:
        rows = reader.execute(
            """SELECT clip_id, text_normalized, audio.bytes, duration FROM read_parquet(?)
            WHERE language='bg' AND speaker_id='plamen_sivov' AND sample_rate=24000
            AND duration BETWEEN 2 AND 10 AND text_normalized IS NOT NULL AND audio.bytes IS NOT NULL
            ORDER BY clip_id""",
            [str(CACHE)],
        )
        while batch := rows.fetchmany(16):
            for clip, text, raw, seconds in batch:
                text = re.sub(r" +([.,!?])", r"\1", normalize(text))
                if not 22 <= len(text) <= 105 or not re.fullmatch(
                    r"[А-Я][А-Яа-яѝЍ .,!?—–-]*[.!?]", text
                ):
                    continue
                key = identity(text)
                if key in seen or not raw.startswith(b"RIFF"):
                    continue
                try:
                    _, info = decode(raw)
                except ValueError:
                    continue
                if (
                    info["issues"]
                    or info["digest"] in hashes
                    or not 2 <= info["duration"] <= 10
                    or abs(seconds - info["duration"]) > 0.1
                ):
                    continue
                seen.add(key)
                hashes.add(info["digest"])
                yield f"{SHARD}/clip_{clip:06}.wav", text, raw
