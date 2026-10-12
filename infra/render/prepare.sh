#!/usr/bin/env bash
# Runs while the image is built: creates the database, its two roles and the tables.
set -euo pipefail

initdb --username=verity --auth=trust --encoding=UTF8 --locale=C.UTF-8 >/dev/null
cat >>"$PGDATA/postgresql.conf" <<'EOF'
# Reachable only through a socket inside the container.
listen_addresses = ''
unix_socket_directories = '/tmp'
shared_buffers = 32MB
max_connections = 20
# Nothing here outlives the container.
fsync = off
full_page_writes = off
autovacuum_max_workers = 1
EOF
pg_ctl start --wait --silent --log=/tmp/prepare.log
createdb --host=/tmp --username=verity verity
psql --host=/tmp --username=verity --quiet verity --command="CREATE ROLE verity_app LOGIN"
MIGRATION_DATABASE_URL="postgresql+psycopg://verity@/verity?host=/tmp" alembic upgrade head
pg_ctl stop --wait --silent

# From here on only the restricted role can connect. The owner, whom row-level security does not
# bind, has no way in while the application runs.
echo "local verity verity_app trust" >"$PGDATA/pg_hba.conf"
