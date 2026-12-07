#!/bin/sh
# Runs once, when the bundled PostgreSQL volume is first created.
# Creates the runtime app role. The audit schema and its INSERT/SELECT-only
# grants come from the Alembic migration (ADR-0007). The password comes from the
# environment and is passed as a psql variable, never interpolated into SQL text.
set -eu

psql -v ON_ERROR_STOP=1 -v app_password="$SCINTILLA_APP_DB_PASSWORD" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE scintilla_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER ROLE scintilla_app PASSWORD :'app_password';
REVOKE ALL ON DATABASE scintilla FROM PUBLIC;
GRANT CONNECT ON DATABASE scintilla TO scintilla_app;
SQL
