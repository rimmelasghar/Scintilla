# Scintilla server image (ARCHITECTURE.md §10.1).
# Multi-stage: dependencies installed from uv.lock with hashes; runtime is slim,
# non-root, and works on a read-only root filesystem.

FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM python:3.12.16-slim-bookworm AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12.16-slim-bookworm AS runtime
# Apply Debian security updates: the release scan fails on fixable HIGH/CRITICAL
# OS findings, and the pinned base image lags behind the security archive.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 scintilla \
 && useradd --system --uid 10001 --gid scintilla --no-create-home --shell /usr/sbin/nologin scintilla
COPY --from=build --chown=root:root /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SCINTILLA_HOST=0.0.0.0
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"]
CMD ["python", "-m", "scintilla"]
