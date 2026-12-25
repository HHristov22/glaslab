import io
import os
import uuid
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app
import corpus
import storage
import worker


@pytest.fixture()
def client(tmp_path, monkeypatch):
    namespace = "test_" + uuid.uuid4().hex
    with storage.db.begin() as c:
        c.exec_driver_sql("create schema " + namespace)
    engine = storage.db.execution_options(schema_translate_map={None: namespace})
    try:
        storage.schema.create_all(engine)
        for module in (app, worker):
            monkeypatch.setattr(module, "db", engine)
            monkeypatch.setattr(module, "DATA", tmp_path)
        with TestClient(app.app) as session:
            for name in ("alpha", "beta"):
                assert session.post(
                    "/api/voices", json={"id": name, "name": name, "origin": "QA"}
                ).is_success
            yield session
    finally:
        with storage.db.begin() as c:
            c.exec_driver_sql("drop schema " + namespace + " cascade")


def sample(f=380):
    x = np.arange(44100) / 22050
    audio = np.sin(2 * np.pi * f * x) * 9000 * (x > 0.25) * (x < 1.78)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 22050, 0, "NONE", "NONE"))
        w.writeframes(audio.astype("<i2").tobytes())
    return buf.getvalue()


def upload(client, id="bg001", raw=None, text=None):
    return client.post(
        "/api/recordings",
        files={"file": ("test.wav", raw or sample())},
        data={
            "voice_id": "alpha",
            "prompt_id": id,
            "spoken_text": text or corpus.prompts[id]["spoken_text"],
        },
    )


def test_corpus():
    from collections import Counter

    assert Counter(p["split"] for p in corpus.prompts.values()) == {
        "train": 100,
        "validation": 10,
        "test": 10,
    }
    assert (
        len({corpus.identity(p["spoken_text"]) for p in corpus.prompts.values()}) == 120
    )


def test_quality(client):
    assert upload(client, raw=b"RIFFbad").status_code == 422
    assert upload(client, raw=sample(0)).json()["issues"]
    assert upload(client).json()["accepted"]
    assert upload(client, "bg002").status_code == 409
    issue = upload(client, "bg002", sample(200), "Друга реплика.").json()
    assert not issue["accepted"]
    url = "/api/recordings/" + issue["id"]
    assert (
        client.patch(
            url, json={"spoken_text": corpus.prompts["bg002"]["spoken_text"]}
        ).json()["issues"]
        == []
    )
    assert client.post(url + "/accept").json()["accepted"]
    assert client.get(url + "/audio").content[:4] == b"RIFF"
    assert client.delete(url).is_success


def test_split_and_queue(client, tmp_path):
    r = upload(client).json()
    upload(client, "bg013", sample(255))
    upload(client, "bg016", sample(520))
    dataset = client.post("/api/datasets", json={"voice_id": "alpha"}).json()
    assert dataset["count"] == 1
    import zipfile

    download = "/api/datasets/" + dataset["id"] + "/download"
    with zipfile.ZipFile(io.BytesIO(client.get(download).content)) as archive:
        assert len(archive.namelist()) == 7
        assert archive.read("metadata.csv").count(b"|") == 1
    folder = tmp_path / "datasets" / dataset["id"]
    assert (folder / "metadata.csv").read_text() == r["id"] + "|" + r[
        "spoken_text"
    ] + "\n"
    assert client.delete("/api/recordings/" + r["id"]).status_code == 409
    job = {
        "voice_id": "beta",
        "dataset_id": dataset["id"],
        "base": "scratch",
        "epochs": 2,
        "device": "cpu",
        "batch_size": 1,
    }
    assert client.post("/api/jobs", json=job).status_code == 409
    job["voice_id"] = "alpha"
    assert (
        client.post(
            "/api/jobs", json={**job, "output_name": "../../escape"}
        ).status_code
        == 422
    )
    j = client.post("/api/jobs", json={**job, "output_name": "probe"}).json()
    assert j["id"].startswith("probe-")
    url = "/api/jobs/" + j["id"]
    assert client.post(url + "/stop").json()["status"] == "stopped"
    assert not worker.run_once()
    assert client.post(url + "/resume").json()["status"] == "queued"
    assert worker.claim()["id"] == j["id"]
    assert client.delete("/api/voices/alpha").status_code == 409
    # Crash recovery must detect tampering before starting any optimizer.
    (folder / "metadata.csv").write_text("tampered")
    assert client.get(download).status_code == 409
    assert worker.run_once()
    assert client.get("/api/state").json()["jobs"][0]["status"] == "failed"
    assert client.delete("/api/voices/alpha").is_success
    assert not folder.exists()


def test_holdout(client):
    r = upload(client, text=corpus.prompts["bg014"]["spoken_text"]).json()
    assert client.post("/api/recordings/" + r["id"] + "/accept").is_success
    assert client.post("/api/datasets", json={"voice_id": "alpha"}).status_code == 422


def test_two_families(client):
    auth = {"X-API-Key": os.environ["GLASLAB_KEY"]}

    def read():
        return client.get("/v1/voices", headers=auth).json()["voices"]

    assert read() == []
    for revision in ["alpha-1", "beta-1", "beta-2"]:
        voice = revision.split("-")[0]
        with app.db.begin() as c:
            c.execute(
                storage.versions.insert().values(
                    id=revision, voice_id=voice, revision=revision, approved=False
                )
            )
        path = app.model_file(revision)
        path.parent.mkdir(parents=True)
        path.symlink_to(app.base / "model.onnx")
        url = "/api/versions/" + revision
        assert client.post(url + "/activate").status_code == 409
        assert client.post(url + "/approve").is_success
        assert client.post(url + "/activate").is_success

    def active():
        return {r["id"]: r["revision"] for r in read()}

    assert active() == {"alpha": "alpha-1", "beta": "beta-2"}
    assert client.post("/api/versions/beta-1/activate").is_success
    assert active() == {"alpha": "alpha-1", "beta": "beta-1"}
    assert client.post("/api/voices/beta/deactivate").is_success
    assert active() == {"alpha": "alpha-1"}
    assert (
        client.get("/api/state", headers={"Origin": "http://example.org"}).status_code
        == 403
    )
    assert client.get("/api/state", headers={"Host": "example.org"}).status_code == 400


def test_custom_script(client):
    payload = {
        "voice_id": "alpha",
        "display_text": "Виждам 2 ябълки.",
        "spoken_text": "Виждам две ябълки.",
    }
    prompt = client.post("/api/prompts", json=payload).json()
    assert client.post("/api/prompts", json=payload).status_code == 409
    assert (
        client.post(
            "/api/prompts",
            json={**payload, "spoken_text": corpus.prompts["bg015"]["spoken_text"]},
        ).status_code
        == 409
    )
    assert upload(client, id=prompt["id"], text=payload["spoken_text"]).json()[
        "accepted"
    ]
    assert client.post("/api/datasets", json={"voice_id": "alpha"}).json()["count"] == 1


def test_distinct_onnx_rollback(client):
    """Use actual independent probe exports when the operator ran the ML checks."""
    paths = []
    for group in ("cpu-dimitar", "mps-dimitar"):
        matches = list(storage.DATA.glob("probe-" + group + "-*/export/model.onnx"))
        if not matches:
            pytest.skip("Run both technical probes first")
        paths.append(matches[0])
    paths.append(app.base / "model.onnx")
    assert len({corpus.digest(p.read_bytes()) for p in paths}) == 3
    headers = {"X-API-Key": os.environ["GLASLAB_KEY"]}

    def speak(rev):
        response = client.post(
            "/v1/tts",
            headers=headers,
            json={
                "voice": rev.split("-")[0],
                "revision": rev,
                "text": "Навън светят фенери.",
            },
        )
        assert (
            response.status_code == 200 and response.headers["X-Model-Revision"] == rev
        )
        with wave.open(io.BytesIO(response.content)) as wav:
            assert wav.getparams()[:3] == (1, 2, 24000) and wav.getnframes() > 0

    for rev, source in zip(("alpha-1", "beta-1", "beta-2"), paths, strict=True):
        with app.db.begin() as c:
            c.execute(
                storage.versions.insert().values(
                    id=rev, voice_id=rev.split("-")[0], revision=rev, approved=True
                )
            )
        app.model_file(rev).parent.parent.mkdir(parents=True)
        app.model_file(rev).parent.symlink_to(source.parent, target_is_directory=True)
        assert client.post("/api/versions/" + rev + "/activate").is_success
        speak(rev)
    assert client.post("/api/versions/beta-1/activate").is_success
    speak("beta-1")
    assert client.post("/api/voices/beta/deactivate").is_success
    speak("alpha-1")
