import subprocess

import pytest
from fastapi.testclient import TestClient
from imageio_ffmpeg import get_ffmpeg_exe

from glaslab.api import create_app


@pytest.mark.integration
def test_real_speech(monkeypatch):
    monkeypatch.delenv("GLASLAB_API_KEY", raising=False)
    with TestClient(create_app()) as c:
        data = set()
        for v in c.get("/v1/voices").json():
            r = c.get(v["sample"])
            assert r.is_success and len(r.content) > 10000
            speech = c.post("/v1/speech", json={"voice": v["id"], "text": "Добър ден!"})
            assert speech.is_success and speech.content.startswith((b"ID3", b"\xff"))
            data.add(speech.content)
        assert len(data) == 6
        for path, fmt in [("speech", "opus"), ("speech", "wav"), ("speech/stream", "mp3")]:
            r = c.post(
                "/v1/" + path,
                json={
                    "voice": "siyana",
                    "text": "Здравейте! Как сте днес?",
                    "format": fmt,
                    "speed": 1.2,
                    "pitch": -1,
                    "volume_db": -2,
                },
            )
            assert r.is_success
            subprocess.run(
                [get_ffmpeg_exe(), "-v", "error", "-xerror", "-i", "pipe:0", "-f", "null", "-"],
                input=r.content,
                check=True,
            )


@pytest.mark.integration
def test_fortune_voices():
    from glaslab import GlasLab
    from glaslab.schemas import Speech

    client = GlasLab(offline=True)
    for name in ("niki", "ivo", "lora"):
        req = Speech(voice=name, text="Късмет голям ще те споходи, на почивка ще те води!")
        parts = client._engine.prepare(req)
        assert [pause for _, pause in parts] == [0, 133 if name == "ivo" else 150]
        assert client._engine.render(req, parts).startswith((b"ID3", b"\xff"))
