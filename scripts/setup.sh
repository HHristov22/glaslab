#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p private
if [[ ! -e .env ]]; then
  printf 'POSTGRES_PASSWORD=%s\nGLASLAB_KEY=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > .env
fi
uv sync --frozen
docker compose up -d --wait
.venv/bin/alembic upgrade head
.venv/bin/python inference.py
(cd web && npm ci && npm run build)
if [[ "${1:-}" == "--training" ]]; then
  (cd ml && uv sync --frozen && .venv/bin/python setup_ml.py)
fi
