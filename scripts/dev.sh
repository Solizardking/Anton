#!/usr/bin/env bash
# Run backend (uvicorn, :8000) and frontend (vite, :5173) together. Ctrl-C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
export ARISTOTLE_MODE="${ARISTOTLE_MODE:-mock}"
PY="${PY:-.venv/bin/python}"
[ -x "$PY" ] || { echo "run 'make install' first"; exit 1; }
[ -d frontend/node_modules ] || { echo "run 'make install' first"; exit 1; }
echo "backend:  http://127.0.0.1:${ARISTOTLE_APP_PORT:-8000}/api/health  (mode: $ARISTOTLE_MODE)"
echo "frontend: http://127.0.0.1:5173"
"$PY" -m uvicorn aristotle_api.main:create_app --factory --host 127.0.0.1 --port "${ARISTOTLE_APP_PORT:-8000}" &
BACK=$!
(cd frontend && ARISTOTLE_APP_BACKEND="http://127.0.0.1:${ARISTOTLE_APP_PORT:-8000}" exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort) &
FRONT=$!
trap 'kill $BACK $FRONT 2>/dev/null; wait 2>/dev/null' INT TERM EXIT
wait -n $BACK $FRONT
