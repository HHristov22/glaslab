"""Read text from stdin, pin an active voice revision and save the WAV locally."""

import io
import os
import sys
import wave
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from dotenv import load_dotenv


def main():
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    directory = root / "private" / "client"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with httpx.Client(
        base_url="http://127.0.0.1:8010",
        trust_env=False,
        timeout=60,
        headers={"X-API-Key": os.environ["GLASLAB_KEY"]},
    ) as client:
        voices = client.get("/v1/voices").raise_for_status().json()["voices"]
        if len(sys.argv) < 2:
            for voice in voices:
                print(voice["id"], voice["revision"])
            return
        revision = next((v["revision"] for v in voices if v["id"] == sys.argv[1]), None)
        if not revision:
            raise SystemExit("Няма активна версия на този глас.")
        response = client.post(
            "/v1/tts",
            json={
                "voice": sys.argv[1],
                "revision": revision,
                "text": sys.stdin.read().strip(),
                "speed": 1.0,
                "melody": 1.0,
            },
        ).raise_for_status()
        if response.headers.get("X-Model-Revision") != revision:
            raise SystemExit("Версията не съвпада.")
        with wave.open(io.BytesIO(response.content), "rb") as wav:
            if wav.getparams()[:3] != (1, 2, 24000) or not wav.getnframes():
                raise SystemExit("Невалиден звук.")
        with NamedTemporaryFile(dir=directory, suffix=".wav", delete=False) as output:
            output.write(response.content)
            print(revision, output.name)


if __name__ == "__main__":
    main()
