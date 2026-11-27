-- Dev stack only. Creates the runtime app role; the audit schema and its
-- INSERT/SELECT-only grants come from the Alembic migration (ADR-0007).
-- The password is a throwaway placeholder for a local container, not a secret.
CREATE ROLE scintilla_app LOGIN PASSWORD 'dev-only-app' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE ALL ON DATABASE scintilla FROM PUBLIC;
GRANT CONNECT ON DATABASE scintilla TO scintilla_app;
