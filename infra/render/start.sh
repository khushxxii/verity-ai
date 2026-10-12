#!/usr/bin/env bash
# Starts the database, Redis and the API. If one of them ends, so does the container, and the host
# starts a new one.
set -euo pipefail

postgres &
redis-server --bind 127.0.0.1 --save "" --maxmemory 25mb --maxmemory-policy noeviction \
  --loglevel warning &
uvicorn verity.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-access-log &
wait -n
exit 1
