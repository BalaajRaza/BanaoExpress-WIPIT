# syntax=docker/dockerfile:1.7
# WIPIT API (FastAPI + SSE) for Render. Build context: backend/
#   docker build -t wipit-api backend
#   docker run -p 8765:8765 -e DATABASE_URL=... -e WIPIT_ENV=production -e WIPIT_JWT_SECRET=... wipit-api

# ---- Stage 1: build wheels into a virtualenv --------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
# pytest and pytest-asyncio are test-only; leave them out of the runtime image.
RUN grep -vE '^(pytest|pytest-asyncio)([<>=~ ]|$)' requirements.txt > requirements.runtime.txt \
 && pip install --upgrade pip \
 && pip install -r requirements.runtime.txt

# ---- Stage 2: runtime -------------------------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8765 \
    WIPIT_ENV=production \
    DEFAULT_AI_PROVIDER=gemini

# git: WIPIT clones and reads repositories to match commits to tasks.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system wipit \
 && useradd --system --gid wipit --home-dir /app --shell /usr/sbin/nologin wipit

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=wipit:wipit alembic.ini ./
COPY --chown=wipit:wipit alembic ./alembic
COPY --chown=wipit:wipit app ./app
COPY --chown=wipit:wipit entrypoint.sh ./entrypoint.sh

# data/ holds logs, cloned repos and the per-install token. On Render it is ephemeral unless a disk is mounted
# at /app/data; the database itself lives in PostgreSQL.
RUN mkdir -p /app/data/logs /app/data/repos \
 && chown -R wipit:wipit /app/data \
 && sed -i 's/\r$//' /app/entrypoint.sh \
 && chmod +x /app/entrypoint.sh

USER wipit

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os, urllib.request, sys; r = urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8765\")}/api/v1/health', timeout=4); sys.exit(0 if r.status == 200 else 1)"

ENTRYPOINT ["/app/entrypoint.sh"]
