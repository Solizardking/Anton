#!/bin/bash
# Starts FastAPI (:8000, public) and the Ergo node (no listener except loopback /healthz) in one machine.
# If either exits, the machine exits so Fly restarts it. The /data volume is chowned, then privileges drop.
set -u
if [ "$(id -u)" = "0" ]; then
  mkdir -p /data && chown -R app:app /data
  export HOME=/home/app
  exec setpriv --reuid=app --regid=app --init-groups "$0" "$@"
fi

aristotle-ergo &
ERGO=$!
python -m aristotle_api &
API=$!
trap 'kill "$ERGO" "$API" 2>/dev/null' TERM INT
wait -n
CODE=$?
kill "$ERGO" "$API" 2>/dev/null
wait
exit "$CODE"
