#!/usr/bin/env bash
# Runs the API (:8000) and the web app (:5173) together. Ctrl-C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PY:-.venv/bin/python}"
PORT="${ANTON_PORT:-8000}"
{ [ -x "$PY" ] && [ -d frontend/node_modules ]; } || { echo "run 'make install' first"; exit 1; }
if [ -f .env ]; then set -a; . ./.env; set +a; fi
echo "open http://127.0.0.1:5173"
"$PY" -m uvicorn anton_api.main:create_app --factory --host 127.0.0.1 --port "$PORT" & BACK=$!
(cd frontend && ANTON_BACKEND="http://127.0.0.1:$PORT" exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort) & FRONT=$!
trap 'kill $BACK $FRONT 2>/dev/null; wait 2>/dev/null' INT TERM EXIT
wait -n $BACK $FRONT
