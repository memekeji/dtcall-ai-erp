#!/bin/bash
set -eu

if [ "$#" -gt 0 ]; then
  exec "$@"
fi

exec daphne -b "${APP_HOST:-0.0.0.0}" -p "${APP_PORT:-8000}" dtcall.asgi:application
