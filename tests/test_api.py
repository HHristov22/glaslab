import io
import re
import time
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from glaslab.api import create_app
from glaslab.audio import encode
from glaslab.engine import phrases
from glaslab.schemas import Speech


class Fake:
    def prepare(self, req):
        return phrases(req)

    def chunk(self, req, part):
        return b"\x08\x00" * 2400

    def render(self, req, items):
        return encode(b"".join(self.chunk(req, i) for i in items), req.format)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("GLASLAB_API_KEY", raising=False)
    with TestClient(create_app(Fake)) as c:
        yield c


def test_inventory(client):
    voices = client.get("/v1/voices").json()
    assert [(v["id"], v["name"], v["gender"]) for v in voices] == [
        ("yavor", "Явор", "male"),
        ("niki", "Ники", "male"),
        ("ivo", "Иво", "male"),
        ("lora", "Лора", "female"),
        ("vera", "Вера", "female"),
        ("siyana", "Сияна", "female"),
    ]
    for v in voices:
        assert set(v) == {"id", "name", "gender", "language", "sample"}
    for path in ["/", "/docs", "/redoc", "/v1/voices/A5/sample"]:
        assert client.get(path).status_code == 404


@pytest.mark.parametrize(
    "bad",
    [
        {"text": "   "},
        {"voice": "A5"},
        {"text": "[жена3] Тест"},
        {"text": "тест " * 900},
        {"speed": 3},
        {"format": "aac"},
        {"other": "x"},
    ],
)
def test_bad_requests(client, bad):
    response = client.post("/v1/speech", json={"voice": "yavor", "text": "Поверително", **bad})
    assert response.status_code == 422
    assert "Поверително" not in response.text


def test_auth(monkeypatch):
    monkeypatch.setenv("GLASLAB_API_KEY", "test")
    with TestClient(create_app(Fake)) as c:
        assert c.get("/health").is_success
        assert c.get("/v1/voices").status_code == 401
        assert c.get("/v1/voices", headers={"Authorization": "Bearer test"}).is_success


def test_phrases():
    r = Speech(
        voice="siyana", text="Първо. Второ!\n\nТрето.", sentence_pause_ms=50, paragraph_pause_ms=200
    )
    assert phrases(r) == [("Първо.", 0), ("Второ!", 50), ("Трето.", 200)]


def test_formats(client):
    r = client.post(
        "/v1/audio/speech",
        json={"input": "Тест", "model": "glaslab", "voice": "yavor", "response_format": "wav"},
    )
    with wave.open(io.BytesIO(r.content)) as w:
        assert w.getframerate() == 24000
    r = client.post(
        "/v1/speech/stream", json={"voice": "siyana", "text": "Тест. Проба.", "format": "pcm"}
    )
    assert len(r.content) == 9600
    assert (
        client.post(
            "/v1/speech/stream", json={"voice": "yavor", "text": "Тест", "format": "wav"}
        ).status_code
        == 422
    )


def test_jobs(client):
    req = {"voice": "ivo", "text": "Проба", "format": "pcm"}
    r = client.post("/v1/batch", json={"items": [req, req]})
    assert r.status_code == 202
    path = r.json()["status_url"]
    for _ in range(100):
        state = client.get(path).json()
        if state["status"] == "done":
            break
        time.sleep(0.01)
    assert len(state["results"]) == 2
    assert len(client.get(state["results"][0]).content) == 4800
    assert client.get(path + "/audio/-1").status_code == 404
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404


def test_pronunciation_and_speaker_safety(client):
    assert (
        Speech(voice="yavor", text="Тест за API.", pronunciations={"API": "ей пи ай"}).text
        == "Тест за ей пи ай."
    )
    assert (
        client.post(
            "/v1/speech",
            json={"voice": "yavor", "text": "Име", "pronunciations": {"Име": "[woman3] Тест"}},
        ).status_code
        == 422
    )


def test_public_api(monkeypatch):
    monkeypatch.setenv("GLASLAB_API_KEY", "old-local-key")
    monkeypatch.setenv("GLASLAB_API_KEYS", "old-cloud-key")
    with TestClient(create_app(Fake, hosted=True, rate_limit=2)) as c:
        assert len(c.get("/v1/voices").json()) == 6
        body = {"voice": "yavor", "text": "Тест", "format": "wav"}
        assert c.post("/v1/speech", content=b"x" * 524289).status_code == 413
        assert c.post("/v1/speech", json=body).content.startswith(b"RIFF")
        path = c.post("/v1/batch", json={"items": [body]}).json()["status_url"]
        result = c.get(path).json()["results"][0]
        assert c.get(result).content.startswith(b"RIFF")
        assert c.get(path + "invalid").status_code == 404
        assert c.delete(path).status_code == 204
        assert c.get(result).status_code == 404
        assert c.get("/v1/voices/yavor/sample").is_success
        limited = c.post("/v1/speech", json=body)
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0
        assert c.get("/v1/voices").is_success


def test_cloud_without_secret(monkeypatch):
    from glaslab.cloud import cloud_app

    monkeypatch.delenv("GLASLAB_API_KEYS", raising=False)
    monkeypatch.delenv("GLASLAB_API_KEY", raising=False)
    assert cloud_app().title == "GlasLab"
    monkeypatch.setenv("GLASLAB_REQUESTS_PER_MINUTE", "0")
    with pytest.raises(RuntimeError):
        cloud_app()


@pytest.mark.parametrize(
    "voice",
    [
        "G2",
        "A6",
        "B2",
        "C5",
        "G1",
        "A3",
        "mila",
        "DF5",
        "raya",
        "DF7",
        "zornitsa",
        "B5",
        "kaloyan",
        "C6",
        "rado",
        "L1",
        "boris",
        "A2",
        "martin",
        "C4",
        "damyan",
        "A4",
        "alex",
        "B4",
        "dani",
        "C2",
    ],
)
def test_removed_voice(client, voice):
    assert client.get(f"/v1/voices/{voice}/sample").status_code == 404
    item = {"voice": voice, "text": "Тест"}
    for route in ["speech", "speech/stream"]:
        assert client.post(f"/v1/{route}", json=item).status_code == 422
    assert client.post("/v1/batch", json={"items": [item]}).status_code == 422
    assert (
        client.post(
            "/v1/audio/speech", json={"model": "glaslab", "voice": voice, "input": "Тест"}
        ).status_code
        == 422
    )


def test_local_samples(client, monkeypatch):
    def unexpected_render(*args):
        pytest.fail("A sample should not run synthesis")

    monkeypatch.setattr(Fake, "render", unexpected_render)
    root = Path(__file__).resolve().parents[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    for voice in client.get("/v1/voices").json():
        path = f"src/glaslab/samples/{voice['id']}.mp3"
        name = voice["name"]
        row = next(line for line in readme.splitlines() if line.startswith(f"| {name} |"))
        _, _, sample, api_name, _ = (cell.strip() for cell in row.split("|"))
        assert re.fullmatch(r"https://github\.com/user-attachments/assets/[0-9a-f-]{36}", sample)
        assert api_name == f"`{voice['id']}`"
        response = client.get(voice["sample"])
        assert response.headers["content-type"] == "audio/mpeg"
        assert response.content == (root / path).read_bytes()
    assert Speech(voice="niki", text="Тест").speed == 1


def test_documented_voice_matches_api(client):
    import json

    reference = Path(__file__).resolve().parents[1] / "docs/api.md"
    example = reference.read_text(encoding="utf-8").split("```json\n", 1)[1].split("```", 1)[0]
    catalog = client.get("/v1/voices").json()
    assert json.loads(example) in catalog
    paths = client.get("/openapi.json").json()["paths"]
    documented = set(
        re.findall(r"\| `(GET|POST|DELETE) (/[^\x60]+)`", reference.read_text(encoding="utf-8"))
    )
    assert documented == {
        (method.upper(), path) for path, methods in paths.items() for method in methods
    } | {("GET", "/openapi.json")}
