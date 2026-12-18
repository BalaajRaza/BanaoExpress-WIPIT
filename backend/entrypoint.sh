#!/bin/sh
# Container entrypoint: check required settings, migrate the database, then start the API.
set -eu

cd /app

if [ "${WIPIT_ENV:-production}" = "production" ]; then
  if [ -z "${DATABASE_URL:-}" ]; then
    echo "entrypoint: DATABASE_URL is not set. A production server needs PostgreSQL; SQLite in a container is lost on every deploy." >&2
    exit 1
  fi
  if [ -z "${WIPIT_JWT_SECRET:-}" ]; then
    echo "entrypoint: WIPIT_JWT_SECRET is not set. Without it every restart signs everyone out, and each worker would reject the others' logins." >&2
    exit 1
  fi
fi

if [ "${DEFAULT_AI_PROVIDER:-}" = "gemini" ] && [ -z "${GEMINI_API_KEY:-}" ]; then
  echo "entrypoint: warning: GEMINI_API_KEY is not set; AI features are off and /api/v1/health reports degraded." >&2
fi

echo "entrypoint: applying database migrations"
alembic upgrade head

# One worker by default: live updates (SSE) go through an in-process event bus, so with several workers a browser
# connected to one worker misses events published by another. Raise WEB_CONCURRENCY only once that bus is shared.
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8765}" \
  --workers "${WEB_CONCURRENCY:-1}" \
  --timeout-keep-alive 65 \
  --proxy-headers \
  --forwarded-allow-ips "*"
