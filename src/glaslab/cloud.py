"""Public, single-replica entry point for hosted deployments."""

import os
from functools import partial

import uvicorn

from .api import create_app
from .engine import Engines


def cloud_app():
    limit = int(os.getenv("GLASLAB_REQUESTS_PER_MINUTE", "20"))
    if limit < 1:
        raise RuntimeError("GLASLAB_REQUESTS_PER_MINUTE must be positive.")
    return create_app(partial(Engines, offline=True, threads=1), hosted=True, rate_limit=limit)


if __name__ == "__main__":
    uvicorn.run(
        cloud_app(),
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        access_log=False,
        limit_concurrency=16,
    )
