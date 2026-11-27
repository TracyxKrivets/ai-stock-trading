#!/bin/bash
# Production entrypoint: run migrations, then start server.
set -e

echo "[entrypoint] Running database migrations..."
alembic upgrade head

echo "[entrypoint] Starting API server (workers=${WORKERS:-2})..."
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port 8000 \
    --workers "${WORKERS:-2}" \
    --proxy-headers \
    --forwarded-allow-ips="*"
