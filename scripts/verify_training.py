"""Two real CPU updates with a stop, checkpoint resume and full API lifecycle in a disposable local schema."""

import argparse
import hashlib
import io
import json
import os
import secrets
import shutil
import sys
import tempfile
import time
import wave
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.schema import CreateSchema, DropSchema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "ml"))

import technical_probe as sample

import storage

VOICE = "cc0_dimitar_probe"
PROMPT = "cc0_0000000001"


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_wav(response, rate):
    check(response.headers["content-type"] == "audio/wav", "Incorrect media type")
    with wave.open(io.BytesIO(response.content)) as stream:
        check(stream.getparams()[:3] == (1, 2, rate), "Invalid WAV parameters")
        count = stream.getnframes()
        data = np.frombuffer(stream.readframes(count), dtype="<i2")
        check(count == len(data) and count > rate / 10 and data.any(), "Invalid signal")
        return count / rate


def prepare(source, data):
    (data / "base").symlink_to(source / "base", target_is_directory=True)
    clip = data / "sample"
    clip.mkdir()
    cached = source / "probe/1.mp3"
    if cached.is_file():
        shutil.copyfile(cached, clip / "1.mp3")
    sample.dataset(clip)  # Verifies the pinned CC0 MP3 even when cached.
    return (clip / "wav/1.wav").read_bytes()


def upload(client, audio):
    client.post(
        "/api/voices",
        json={
            "id": VOICE,
            "name": "Димитър · техническа проба",
            "origin": f"CC0 {sample.SAMPLE}",
        },
    ).raise_for_status()
    take = (
        client.post(
            "/api/recordings",
            data={
                "voice_id": VOICE,
                "prompt_id": PROMPT,
                "spoken_text": sample.TRANSCRIPT,
            },
            files={"file": ("sample.wav", audio, "audio/wav")},
        )
        .raise_for_status()
        .json()
    )
    check(take["accepted"] and not take["issues"], "CC0 sample failed quality checks")
    dataset = (
        client.post("/api/datasets", json={"voice_id": VOICE}).raise_for_status().json()
    )
    check(dataset["count"] == 1, "Expected exactly one accepted clip")
    return dataset["id"]


def run(client, data, audio, key, base):
    import worker

    check(worker.db is storage.db and worker.DATA == data, "Worker is not isolated")
    headers = {"X-API-Key": key}

    def catalog():
        return (
            client.get("/v1/voices", headers=headers)
            .raise_for_status()
            .json()["voices"]
        )

    def state():
        return client.get("/api/state").raise_for_status().json()

    check(not state()["voices"] and not catalog(), "Schema not empty")
    dataset = upload(client, audio)
    job = (
        client.post(
            "/api/jobs",
            json={
                "voice_id": VOICE,
                "dataset_id": dataset,
                "device": "cpu",
                "epochs": 2,
                "batch_size": 1,
                "base": base,
            },
        )
        .raise_for_status()
        .json()
    )
    started = time.monotonic()
    job_url = f"/api/jobs/{job['id']}"
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(worker.run_once)
        while state()["jobs"][0]["status"] != "running":
            check(
                not running.done() and time.monotonic() - started < 20,
                "Worker failed to start",
            )
            time.sleep(0.05)
        client.post(f"{job_url}/stop").raise_for_status()
        check(running.result(), "Worker did not claim job")
    paused = state()
    initial = paused["jobs"][0]
    check(initial["status"] == "stopped" and not paused["versions"], "Stop failed")
    check(initial["progress"]["checkpoint_step"] == 1, "Missing first checkpoint")
    check(
        (data / "runs" / job["id"] / "last.ckpt").is_file(), "Missing checkpoint file"
    )
    client.post(f"{job_url}/resume").raise_for_status()
    worker.run_once()
    elapsed = time.monotonic() - started
    result = state()
    trained = result["jobs"][0]
    check(
        trained["id"] == job["id"] and trained["status"] == "completed",
        f"Worker failed with status {trained['status']}",
    )
    progress = trained["progress"]
    check(
        progress["step"] == 2 and np.isfinite(progress["loss"]),
        "No valid training step",
    )
    candidate = result["versions"][0]
    revision = candidate["revision"]
    check(
        not candidate["approved"] and not catalog(),
        "Candidate was published automatically",
    )
    url = f"/api/versions/{revision}"
    check(
        client.post(f"{url}/activate").status_code in (403, 409, 422),
        "Unapproved activation",
    )
    archive = client.get(f"{url}/download").raise_for_status()
    with zipfile.ZipFile(io.BytesIO(archive.content)) as package:
        manifest = json.loads(package.read("manifest.json"))
        for name in ("model.onnx", "model.onnx.json"):
            actual = hashlib.sha256(package.read(name)).hexdigest()
            check(actual == manifest["files"][name], "Export hash mismatch")
        check(
            manifest["cpu_test"]["provider"] == "CPUExecutionProvider", "No CPU probe"
        )
        check(
            manifest["signature"]["clips"] == 1
            and bool(manifest["signature"]["base_sha256"]) == (base == "dimitar"),
            "Missing training provenance",
        )
    prompt = next(p for p in result["prompts"] if p["split"] == "test")
    metrics = {}
    for model in ("dimitar", revision):
        response = client.post(
            "/api/compare", json={"revision": model, "prompt_id": prompt["id"]}
        ).raise_for_status()
        metrics["baseline" if model == "dimitar" else "candidate"] = {
            "duration": verify_wav(response, 22050),
            "latency_ms": float(response.headers["X-Latency-Ms"]),
            "rtf": float(response.headers["X-RTF"]),
        }
    # Exercise transitions only in this throwaway schema. No quality endorsement.
    client.post(f"{url}/approve").raise_for_status()
    check(not catalog(), "Approval unexpectedly activated a version")
    client.post(f"{url}/activate").raise_for_status()
    check(
        [(v["id"], v["revision"]) for v in catalog()] == [(VOICE, revision)],
        "Bad catalog",
    )
    request = {"voice": VOICE, "revision": revision, "text": prompt["spoken_text"]}
    response = client.post("/v1/tts", headers=headers, json=request).raise_for_status()
    check(response.headers["X-Model-Revision"] == revision, "Revision mismatch")
    duration = verify_wav(response, 24000)
    client.post(f"/api/voices/{VOICE}/deactivate").raise_for_status()
    check(not catalog(), "Deactivation failed")
    check(
        client.post("/v1/tts", headers=headers, json=request).status_code == 409,
        "Inactive revision still accessible",
    )
    return {
        "base": base,
        "resumed_from": initial["progress"]["checkpoint_step"],
        "step": progress["step"],
        "loss": progress["loss"],
        "worker_seconds": elapsed,
        "comparison": metrics,
        "tts_24000_seconds": duration,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", choices=["dimitar", "scratch"], default="dimitar")
    args = parser.parse_args()
    os.umask(0o077)
    source = storage.DATA
    admin = storage.db
    name = "verify_" + uuid4().hex
    key = secrets.token_urlsafe(32)
    os.environ["GLASLAB_KEY"] = key
    isolated = create_engine(
        storage.url,
        hide_parameters=True,
        connect_args={"options": f"-csearch_path={name}"},
    )
    with tempfile.TemporaryDirectory(prefix="verify-", dir=source) as folder:
        data = Path(folder)
        audio = prepare(source, data)
        with admin.begin() as conn:
            conn.execute(CreateSchema(name))
        try:
            with isolated.begin() as conn:
                check(
                    conn.scalar(text("select current_schema()")) == name, "Wrong schema"
                )
                storage.schema.create_all(conn)
            storage.db = isolated
            storage.DATA = data
            # Import only after isolating storage, including references captured at import.
            import app

            check(app.db is isolated and app.DATA == data, "API is not isolated")
            app.prompts[PROMPT] = {
                "id": PROMPT,
                "split": "train",
                "spoken_text": sample.TRANSCRIPT,
                "display_text": sample.TRANSCRIPT,
            }
            with TestClient(app.app) as client:
                result = run(client, data, audio, key, args.base)
        finally:
            isolated.dispose()
            with admin.begin() as conn:
                conn.execute(DropSchema(name, cascade=True))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
