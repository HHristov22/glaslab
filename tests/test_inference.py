import io
import wave

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import inference

MODEL = inference.BASE / "model.onnx"
AUTH = {"X-API-Key": "local-test-only"}
REQUEST = {"text": "Реката тече покрай града.", "voice": "test_bg"}
REAL = pytest.mark.skipif(
    not MODEL.is_file(), reason="Run python inference.py to fetch Dimitar"
)


@pytest.fixture()
def client():
    app = FastAPI()
    rows = [
        {"id": "test_bg", "name": "Проба", "revision": "test_bg-v2", "path": MODEL},
        {
            "id": "absent",
            "name": "Липсва",
            "revision": "absent-v1",
            "path": MODEL / "missing",
        },
    ]
    app.include_router(inference.make_router(lambda: rows, AUTH["X-API-Key"]))
    with TestClient(app) as session:
        yield session


def test_catalog_is_private(client):
    assert client.get("/v1/voices").status_code == 401
    assert (
        client.post("/v1/tts", headers={"X-API-Key": "wrong"}, json=REQUEST).status_code
        == 401
    )
    rows = client.get("/v1/voices", headers=AUTH).json()["voices"]
    assert rows[0] == {"id": "test_bg", "name": "Проба", "revision": "test_bg-v2"}


@pytest.mark.parametrize(
    "changes,status",
    [
        ({"speed": 0.79}, 422),
        ({"speed": 1.21}, 422),
        ({"melody": 1.1}, 422),
        ({"text": ""}, 422),
        ({"text": "  "}, 422),
        ({"text": "ж" * 401}, 422),
        ({"text": "<voice name='a'>глас</voice>"}, 422),
        ({"text": "[[voice]]"}, 422),
        ({"speaker_id": 1}, 422),
        ({"revision": "test_bg-v1"}, 409),
        ({"voice": "missing", "revision": "test_bg-v2"}, 409),
        ({"voice": "missing"}, 503),
        ({"voice": "absent"}, 503),
    ],
)
def test_bad_request(client, changes, status):
    response = client.post("/v1/tts", headers=AUTH, json=REQUEST | changes)
    assert response.status_code == status


def test_backpressure(client):
    with inference._LOCK:
        response = client.post("/v1/tts", headers=AUTH, json=REQUEST)
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_verify_rejects_modified_file(tmp_path):
    file = tmp_path / "model.onnx"
    file.write_bytes(b"not a model")
    with pytest.raises(ValueError):
        inference.verify(file, file.stat().st_size, "0" * 64)


@REAL
def test_baseline():
    inference.install_base()
    voice = inference._voice(MODEL)
    assert voice.session.get_providers() == ["CPUExecutionProvider"]
    assert any(voice.phonemize(REQUEST["text"]))
    wav, latency, rtf = inference.comparison(MODEL, REQUEST["text"])
    samples = inference._pcm(wav)
    assert samples.size > 22050 // 2
    assert 500 < np.max(np.abs(samples)) < 32000
    assert latency > 0
    assert rtf == pytest.approx((latency / 1000) / (samples.size / 22050))


@REAL
def test_real_speech(client):
    durations = []
    for speed in [0.8, 1.2]:
        body = REQUEST | {"speed": speed, "melody": 1.0, "revision": "test_bg-v2"}
        response = client.post("/v1/tts", headers=AUTH, json=body)
        assert response.status_code == 200
        assert response.headers["X-Model-Revision"] == body["revision"]
        assert response.headers["Content-Type"] == "audio/wav"
        assert response.headers["Cache-Control"] == "private, no-store"
        with wave.open(io.BytesIO(response.content), "rb") as wav:
            assert wav.getparams()[:3] == (1, 2, 24000)
            frames = wav.getnframes()
            samples = np.frombuffer(wav.readframes(frames), dtype="<i2")
            assert samples.size == frames > 12000
            assert np.max(samples) > 500
            durations.append(frames / 24000)
    assert durations[0] > durations[1]
