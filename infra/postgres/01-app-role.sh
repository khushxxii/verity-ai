#!/bin/bash
# Creates the role the application connects as. It is neither the owner nor a superuser, so
# row-level security applies to it. Runs once, when the database volume is first created.
set -euo pipefail
: "${APP_DB_PASSWORD:?APP_DB_PASSWORD must be set}"
# The heredoc is quoted: psql, not the shell, quotes the password.
psql -v ON_ERROR_STOP=1 -v password="$APP_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE verity_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'password';
SQL
