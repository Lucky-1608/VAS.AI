#!/usr/bin/env bash
# Single Container App deployment: the HTTP service and worker share a revision.
set -euo pipefail

alembic -c infra/alembic.ini upgrade head
python -m apps.worker.main &
worker_pid=$!
uvicorn apps.api.main:app --host 0.0.0.0 --port 8000 --proxy-headers &
api_pid=$!

stop_children() {
    kill -TERM "$api_pid" "$worker_pid" 2>/dev/null || true
    wait "$api_pid" "$worker_pid" 2>/dev/null || true
}
trap stop_children EXIT
trap 'exit 0' TERM INT

# Let the platform restart both processes if either one exits unexpectedly.
wait -n "$api_pid" "$worker_pid"
exit 1
