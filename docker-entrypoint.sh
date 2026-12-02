#!/bin/bash
set -eu

if [ "$#" -gt 0 ]; then
  exec "$@"
fi

python manage.py prepare_database --startup

exec gunicorn dtcall.asgi:application \
  --bind "${APP_HOST:-0.0.0.0}:${APP_PORT:-8000}" \
  --worker-class uvicorn.workers.UvicornWorker \
  --workers "${GUNICORN_WORKERS:-4}" \
  --timeout "${GUNICORN_TIMEOUT:-120}" \
  --graceful-timeout "${GUNICORN_GRACEFUL_TIMEOUT:-30}" \
  --max-requests "${GUNICORN_MAX_REQUESTS:-2000}" \
  --max-requests-jitter "${GUNICORN_MAX_REQUESTS_JITTER:-200}"
