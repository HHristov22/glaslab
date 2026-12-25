"""Fixed local catalog. Only published corpora with documented training rights."""

import fcntl
import io
import re
import shutil
import subprocess
import time
import wave
import zipfile
from dataclasses import dataclass, replace

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

import corpus
from scripts import import_dimitar as dimitar
from storage import custom_prompts, datasets, imports, jobs, recordings, voices

PLAMEN = "https://huggingface.co/datasets/raditotev/bg-audiobooks-tts"


@dataclass(frozen=True)
class Profile:
    name: str
    description: str
    count: int = 24
    pitch: float = 1
    tempo: float = 1
    speaker: str = "dimitar"
    epochs: int = 1

    @property
    def origin(self):
        if self.speaker == "plamen":
            return "Пламен Сивов · Radi Totev · CC0 · " + PLAMEN
        if self.pitch == 1 and self.tempo == 1:
            return dimitar.ORIGIN
        return (
            f"Димитър · CC0 · височина ×{self.pitch}, темпо ×{self.tempo} · "
            + dimitar.SOURCE
        )


PROFILES = {
    "santa_bg": Profile(
        "Дядо Коледа", "Плътен, бавен празничен разказвач.", 24, 0.81, 0.88, epochs=2
    ),
    "elf_bg": Profile("Елф", "Висок и пъргав приказен глас.", 24, 1.31, 1.16, epochs=2),
    "plamen_bg": Profile(
        "Пламен Сивов",
        "Българска аудиокнига. Автоматична транскрипция за проверка.",
        32,
        speaker="plamen",
    ),
    "orion_bg": Profile(
        "Орион", "Нисък и отчетлив глас за кратки съобщения.", 24, 0.90, 1.08
    ),
    "spark_bg": Profile("Искра", "Светъл, спокоен приказен глас.", 24, 1.15, 0.96),
    "dimitar_bg": Profile(
        "Димитър · CC0", "Разширена проба с оригиналните записи на Димитър.", 64
    ),
}
WAITING = {
    "freeman": "Морган Фрийман",
    "danailov": "Стефан Данаилов",
    "maravilya": "Лилия Маравиля",
}


def submit(api, ids, limit=None):
    api.require(
        ids and len(ids) == len(set(ids)) and set(ids) <= PROFILES.keys(),
        "Изберете само разрешени източници.",
        422,
    )
    with api.db.begin() as c:
        c.execute(select(func.pg_advisory_xact_lock(51908010)))
        for key in ids:
            row = (
                c.execute(select(imports).where(imports.c.id == key)).mappings().first()
            )
            api.require(
                not row or row["status"] not in ("queued", "importing"),
                "Вече има заявен импорт.",
                409,
            )
            active = c.scalar(
                select(jobs.c.id).where(
                    jobs.c.voice_id == key,
                    jobs.c.status.in_(("queued", "running", "stopping")),
                )
            )
            api.require(not active, "Вече има активна сесия.", 409)
            values = {
                "status": "queued",
                "target": limit,
                "error": None,
                "job_id": None,
                "created": func.clock_timestamp(),
            }
            c.execute(
                insert(imports)
                .values(id=key, **values)
                .on_conflict_do_update(index_elements=["id"], set_=values)
            )
    return {"queued": ids}


def clips(profile):
    if profile.speaker == "plamen":
        from plamen import iter_clips

        yield from iter_clips()
        return
    dimitar.verify()
    with zipfile.ZipFile(dimitar.ARCHIVE) as archive:
        names = set(archive.namelist())
        for name in sorted(names):
            if name.endswith(".webm") and name[:-5] + ".txt" in names:
                yield (
                    name,
                    archive.read(name[:-5] + ".txt").decode("utf-8-sig"),
                    archive.read(name),
                )


def character_effect(wav, profile):
    filters = f"asetrate={round(22050 * profile.pitch)},aresample=22050,atempo={profile.tempo / profile.pitch:.6f}"
    audio = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-f",
            "wav",
            "-i",
            "pipe:0",
            "-af",
            filters,
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=wav,
        capture_output=True,
        timeout=15,
        check=True,
    ).stdout
    buf = io.BytesIO()
    with wave.open(buf, "wb") as stream:
        stream.setparams((1, 2, 22050, 0, "NONE", "NONE"))
        stream.writeframes(audio)
    return buf.getvalue(), filters


def prepare(raw, profile):
    wav, info = corpus.decode(raw)
    if info["issues"] or not 2 <= info["duration"] <= 10:
        return None
    if profile.pitch != 1 or profile.tempo != 1:
        audio, filters = character_effect(wav, profile)
        wav, changed = corpus.decode(audio)
        if changed["issues"]:
            return None
        changed.update(original_hash=info["original_hash"], format=info["format"])
        info = changed
        info["metrics"]["ffmpeg"] = filters
    return wav, info


def collect(api, key, profile):
    # Reuse only source-matched takes. Never include a user's other takes automatically.
    with api.db.begin() as c:
        c.execute(
            insert(voices)
            .values(
                id=key,
                name=profile.name,
                language="bg",
                description=profile.description,
                origin=profile.origin,
            )
            .on_conflict_do_nothing()
        )
        voice = api.get(c, voices, key, True)
        api.require(
            voice["origin"] == profile.origin, "Конфликт с произхода на гласа.", 409
        )
        known = {
            p["canonical"]: p["id"]
            for p in api.rows(c, custom_prompts, custom_prompts.c.voice_id == key)
        }
        existing = {
            r["prompt_id"]: r
            for r in api.rows(c, recordings, recordings.c.voice_id == key)
            if r["accepted"]
        }
    used = {
        corpus.identity(p[k])
        for p in corpus.prompts.values()
        for k in ("display_text", "spoken_text")
    }
    selected = []
    hashes = set()
    for name, text, raw in clips(profile):
        text = corpus.normalize(text)
        canonical = corpus.identity(text)
        if (
            not 16 <= len(text) <= 160
            or not canonical
            or canonical in used
            or re.search(r"[^А-Яа-яѝЍ .,!?—–„“:;…\-]", text)
        ):
            continue
        pid = known.get(canonical)
        previous = existing.get(pid)
        if pid and (
            not previous
            or previous["original_hash"] != corpus.digest(raw)
            or previous["normalized"] != text
        ):
            continue
        if previous:
            rid = previous["id"]
            digest = previous["digest"]
        else:
            try:
                result = prepare(raw, profile)
            except ValueError:
                continue
            if result is None:
                continue
            wav, info = result
            digest = info["digest"]
            if digest in hashes:
                continue
            info["metrics"]["source_clip"] = name
            rid = api.uid()
            pid = "custom_" + api.uid()
            folder = api.DATA / "recordings" / rid
            try:
                with api.db.begin() as c:
                    api.get(c, voices, key, True)
                    c.execute(
                        custom_prompts.insert().values(
                            id=pid,
                            voice_id=key,
                            canonical=canonical,
                            split="train",
                            display_text=text,
                            spoken_text=text,
                        )
                    )
                    c.execute(
                        recordings.insert().values(
                            id=rid,
                            voice_id=key,
                            prompt_id=pid,
                            display_text=text,
                            spoken_text=text,
                            normalized=text,
                            accepted=True,
                            **info,
                        )
                    )
                    folder.mkdir(parents=True)
                    (folder / "original").write_bytes(raw)
                    (folder / "audio.wav").write_bytes(wav)
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise
        selected.append((rid, text))
        hashes.add(digest)
        used.add(canonical)
        if len(selected) == profile.count:
            return selected
    raise ValueError("Insufficient clips")


def process(api, key):
    p = PROFILES[key]
    with api.db.connect() as c:
        target = c.scalar(select(imports.c.target).where(imports.c.id == key))
    if target:
        p = replace(p, count=target)
    selected = collect(api, key, p)
    dataset_id = api.uid()
    folder = api.DATA / "datasets" / dataset_id
    with api.db.begin() as c:
        voice = api.get(c, voices, key, True)
        rows = [api.get(c, recordings, rid, True) for rid, _ in selected]
        if voice["origin"] != p.origin or not all(
            r["accepted"] and r["normalized"] == t and r["voice_id"] == key
            for r, (_, t) in zip(rows, selected, strict=True)
        ):
            raise ValueError("Recording changed")
        snapshot = corpus.snapshot(folder, api.DATA / "recordings", rows, voice)
        c.execute(datasets.insert().values(id=dataset_id, voice_id=key, **snapshot))
        job = api.queue_training(
            c,
            api.Training(
                voice_id=key,
                dataset_id=dataset_id,
                device="cpu",
                epochs=p.epochs,
                batch_size=4,
                base="dimitar",
                output_name="library",
            ),
        )
        c.execute(
            update(imports)
            .where(imports.c.id == key)
            .values(status="submitted", job_id=job["id"])
        )


def once(api):
    with (api.DATA / "library.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        with api.db.begin() as c:
            key = c.scalar(
                select(imports.c.id)
                .where(imports.c.status.in_(("queued", "importing")))
                .order_by(imports.c.created)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if not key:
                return False
            c.execute(
                update(imports).where(imports.c.id == key).values(status="importing")
            )
        try:
            process(api, key)
        except Exception as exc:  # noqa: BLE001 - isolate failure of one external source
            print("Library import failed", key, type(exc).__name__, flush=True)
            reason = (
                getattr(exc, "detail", None)
                or "Неуспешен импорт. Проверете източника, броя записи и базовия модел."
            )
            with api.db.begin() as c:
                c.execute(
                    update(imports)
                    .where(imports.c.id == key)
                    .values(status="failed", error=reason)
                )
        return True


def catalog(api):
    with api.db.connect() as c:
        requests = {r["id"]: r for r in api.rows(c, imports)}
        people = {r["id"]: r for r in api.rows(c, voices)}
        sessions = {r["id"]: r for r in api.rows(c, jobs)}
        versions_by_id = {r["id"]: r["revision"] for r in api.rows(c, api.versions)}
        by_run = {}
        for record in requests.values():
            j = sessions.get(record["job_id"])
            if j:
                members = c.scalar(
                    select(datasets.c.members).where(datasets.c.id == j["dataset_id"])
                )
                if members:
                    by_run[j["id"]] = c.execute(
                        select(func.count(), func.sum(recordings.c.duration)).where(
                            recordings.c.id.in_(members)
                        )
                    ).one()
        counts = {
            key: (count, seconds)
            for key, count, seconds in c.execute(
                select(
                    recordings.c.voice_id, func.count(), func.sum(recordings.c.duration)
                )
                .where(recordings.c.accepted)
                .group_by(recordings.c.voice_id)
            )
        }
    items = []
    for key, p in PROFILES.items():
        req = requests.get(key, {})
        job = sessions.get(req.get("job_id"))
        person = people.get(key)
        status = req.get("status", "available")
        reason = req.get("error")
        revision = preview = step = job_id = None
        if status == "submitted":
            status = "available"
            if job and job["voice_id"] == key:
                job_id = job["id"]
                status = job["status"]
                step = api.progress(job_id).get("step")
                reason = job["error"]
                revision = versions_by_id.get(job_id)
                if revision and status == "completed":
                    preview = f"/api/library/{key}/sample?revision={revision}"
        if person and person["origin"] != p.origin and status == "available":
            status = "waiting"
            reason = "Идентификаторът вече принадлежи на друг източник."
        count, duration = by_run.get(job_id, counts.get(key, (0, 0)))
        plamen = p.speaker == "plamen"
        source = "Пламен Сивов · Radi Totev" if plamen else "Димитър · CC0 · OHF-Voice"
        if p.pitch != 1:
            source += f" · височина ×{p.pitch}, темпо ×{p.tempo}"
        items.append(
            {
                "id": key,
                "name": p.name,
                "description": p.description,
                "source": source,
                "url": PLAMEN
                if plamen
                else "https://github.com/OHF-Voice/voice-datasets",
                "license": "CC0",
                "status": status,
                "reason": reason,
                "voice_id": key if person else None,
                "accepted": count,
                "seconds": duration,
                "limit": req.get("target") or p.count,
                "job_id": job_id,
                "step": step,
                "revision": revision,
                "preview": preview,
                "styled": preview + "&effect=true"
                if preview and p.pitch != 1
                else None,
            }
        )
    for key, name in WAITING.items():
        items.append(
            {
                "id": key,
                "name": name,
                "description": "Заявен глас. Няма създаден модел.",
                "source": "Няма потвърден източник",
                "url": None,
                "license": "",
                "status": "waiting",
                "reason": "Необходим е корпус с изрично разрешение за обучение на този глас.",
                "voice_id": None,
                "accepted": 0,
                "seconds": 0,
                "limit": 0,
                "job_id": None,
                "step": None,
                "revision": None,
                "preview": None,
            }
        )
    return {
        "items": items,
        "busy": any(r["status"] in ("queued", "importing") for r in requests.values()),
    }


def run():
    from sqlalchemy.exc import SQLAlchemyError

    import app

    while True:
        try:
            if not once(app):
                time.sleep(2)
        except SQLAlchemyError:
            time.sleep(5)
