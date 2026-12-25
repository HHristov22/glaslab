import asyncio
import time


async def run_batch(engine, job, work):
    job["state"] = "running"
    try:
        for req, parts in work:
            data = await asyncio.to_thread(engine.render, req, parts)
            if sum(len(x[0]) for x in job["files"]) + len(data) > 32 * 1024**2:
                raise ValueError("limit")
            job["files"].append((data, req.format))
        job["state"] = "done"
    except Exception:
        job["files"].clear()
        job["state"] = "failed"
    finally:
        job["expires"] = time.monotonic() + 900


def expire(jobs):
    now = time.monotonic()
    for key in list(jobs):
        if jobs[key].get("expires", float("inf")) <= now:
            del jobs[key]


async def clean(jobs):
    while True:
        await asyncio.sleep(30)
        expire(jobs)
