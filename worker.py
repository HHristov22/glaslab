"""One local training slot. PostgreSQL owns state; the child inherits the slot lock."""

import fcntl
import json
import os
import subprocess
import time

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from corpus import digest
from storage import DATA, ROOT, datasets, db, jobs, versions


def verify_dataset(folder, expected):
    manifest = (folder / "manifest.json").read_bytes()
    if digest(manifest) != expected:
        raise ValueError
    doc = json.loads(manifest)
    if digest((folder / "metadata.csv").read_bytes()) != doc["metadata_sha256"]:
        raise ValueError
    for r in doc["records"]:
        if digest((folder / "wav" / (r["id"] + ".wav")).read_bytes()) != r["sha256"]:
            raise ValueError


def claim():
    with db.begin() as c:
        # A previous child can no longer be writing when we hold the inherited lock.
        c.execute(
            update(jobs).where(jobs.c.status == "stopping").values(status="stopped")
        )
        c.execute(
            update(jobs)
            .where(jobs.c.status == "running", jobs.c.attempts >= 3)
            .values(status="failed", error="Прекъснат процес. Проверете ресурсите.")
        )
        row = (
            c.execute(
                select(jobs)
                .where(jobs.c.status.in_(["queued", "running"]))
                .order_by(jobs.c.created)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .first()
        )
        if not row:
            return None
        c.execute(
            update(jobs)
            .where(jobs.c.id == row["id"])
            .values(status="running", attempts=jobs.c.attempts + 1, error=None)
        )
        return dict(
            row,
            digest=c.scalar(
                select(datasets.c.digest).where(datasets.c.id == row["dataset_id"])
            ),
        )


def execute(job, slot):
    run = DATA / "runs" / job["id"]
    config = json.loads((run / "config.json").read_text())
    folder = DATA / "datasets" / job["dataset_id"]
    if str(folder) != config["dataset"] or any(
        config[k] != job[k]
        for k in ("voice_id", "device", "epochs", "batch_size", "base", "dataset_id")
    ):
        raise ValueError
    verify_dataset(folder, job["digest"])
    env = {
        k: os.environ[k]
        for k in ("PATH", "HOME", "TMPDIR", "CUDA_VISIBLE_DEVICES", "LD_LIBRARY_PATH")
        if k in os.environ
    }
    subprocess.run(
        [ROOT / "ml/.venv/bin/python", "-m", "engine", run],
        cwd=ROOT / "ml",
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        pass_fds=(slot.fileno(),),
        check=True,
    )
    stats = json.loads((run / "progress.json").read_text())
    if stats["status"] == "stopped":
        return "stopped"
    if stats["status"] != "completed":
        raise ValueError
    output = run / "export"
    manifest = json.loads((output / "manifest.json").read_text())
    for name in ("model.onnx", "model.onnx.json"):
        if digest((output / name).read_bytes()) != manifest["files"][name]:
            raise ValueError
    return "completed"


def run_once():
    with (DATA / "training.lock").open("a") as slot:
        try:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        job = claim()
        if not job:
            return False
        error = None
        try:
            status = execute(job, slot)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            status = "queued" if job["attempts"] < 1 else "failed"
            error = "Неуспешна стъпка. Проверете устройството, файловете и средата на Piper."
        with db.begin() as c:
            current = c.scalar(
                select(jobs.c.status).where(jobs.c.id == job["id"]).with_for_update()
            )
            if status == "completed":
                c.execute(
                    versions.insert().values(
                        id=job["id"],
                        voice_id=job["voice_id"],
                        revision=job["voice_id"] + "-" + job["id"],
                        approved=False,
                    )
                )
            elif current == "stopping":
                status = "stopped"
            c.execute(
                update(jobs)
                .where(jobs.c.id == job["id"])
                .values(status=status, error=error)
            )
        return True


if __name__ == "__main__":
    import threading

    import library

    os.umask(0o077)
    threading.Thread(target=library.run, daemon=True, name="library-import").start()
    while True:
        try:
            if not run_once():
                time.sleep(2)
        except SQLAlchemyError:
            time.sleep(5)
