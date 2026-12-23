#!/bin/sh
# A mounted volume belongs to root, so hand it to the app user first, then start the server as that user.
set -eu
if [ "$(id -u)" = 0 ]; then
  chown -R app:app /data
  export HOME=/home/app
  exec setpriv --reuid=app --regid=app --init-groups python -m anton_api
fi
exec python -m anton_api
