#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
docker compose up -d --wait
.venv/bin/alembic upgrade head
for port in 5190 8010; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null; then
    echo "Port $port already occupied. Check http://127.0.0.1:5190/#studio"
    exit 1
  fi
done
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8010 --no-access-log &
api=$!
.venv/bin/python worker.py &
worker=$!
(cd web && exec node_modules/.bin/vite preview --host 127.0.0.1 --port 5190 --strictPort) &
web=$!
cleanup() {
  kill "$api" "$worker" "$web" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 0' TERM INT
while kill -0 "$api" && kill -0 "$worker" && kill -0 "$web"; do sleep 2; done
exit 1
