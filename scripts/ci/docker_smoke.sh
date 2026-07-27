#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROJECT_NAME="dtcall-ci-smoke-${CI_RUN_ID:-$$}"
IMAGE="dtcall-ci-smoke:${CI_COMMIT_SHA:-local}"
CONTAINER="dtcall-ci-smoke-${CI_RUN_ID:-$$}"
STATIC_VOLUME="dtcall-ci-static-${CI_RUN_ID:-$$}"
PORT="${DTCALL_SMOKE_PORT:-18080}"

export DJANGO_SECRET_KEY="${DJANGO_SECRET_KEY:-ci-docker-smoke-secret}"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-ci-postgres-password}"
export REDIS_PASSWORD="${REDIS_PASSWORD:-ci-redis-password}"

cleanup() {
    set +e
    docker rm -f "$CONTAINER" >/dev/null 2>&1
    docker compose -p "$PROJECT_NAME" -f "$ROOT_DIR/docker-compose.yml" down \
        --volumes --remove-orphans >/dev/null 2>&1
    docker volume rm "$STATIC_VOLUME" >/dev/null 2>&1
    docker image rm "$IMAGE" >/dev/null 2>&1
}

trap cleanup EXIT

cd "$ROOT_DIR"

docker build --tag "$IMAGE" .
docker volume create "$STATIC_VOLUME" >/dev/null

image_user="$(docker image inspect --format '{{.Config.User}}' "$IMAGE")"
case "$image_user" in
    ''|root|0|0:0)
        echo 'Docker smoke failed: image must run as a non-root user.' >&2
        exit 1
        ;;
esac

docker run --rm \
    --mount type=volume,source="$STATIC_VOLUME",target=/app/staticfiles \
    --env DATABASE_ENGINE=sqlite \
    --env DATABASE_NAME=/tmp/dtcall-collectstatic.sqlite3 \
    --env DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 \
    --env CSRF_TRUSTED_ORIGINS=http://localhost \
    --env DEBUG=False \
    --env SECURE_SSL_REDIRECT=False \
    --env SESSION_COOKIE_SECURE=False \
    --env CSRF_COOKIE_SECURE=False \
    --env SECURE_HSTS_SECONDS=0 \
    --env ONLYOFFICE_ENABLED=false \
    --env ONLYOFFICE_JWT_SECRET= \
    --env DJANGO_SECRET_KEY="$DJANGO_SECRET_KEY" \
    "$IMAGE" python manage.py collectstatic --noinput

docker run --detach \
    --name "$CONTAINER" \
    --publish "127.0.0.1:${PORT}:8000" \
    --mount type=volume,source="$STATIC_VOLUME",target=/app/staticfiles \
    --env APP_HOST=0.0.0.0 \
    --env APP_PORT=8000 \
    --env DATABASE_ENGINE=sqlite \
    --env DATABASE_NAME=/tmp/dtcall-smoke.sqlite3 \
    --env DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 \
    --env CSRF_TRUSTED_ORIGINS=http://localhost \
    --env DEBUG=False \
    --env SECURE_SSL_REDIRECT=False \
    --env SESSION_COOKIE_SECURE=False \
    --env CSRF_COOKIE_SECURE=False \
    --env SECURE_HSTS_SECONDS=0 \
    --env ONLYOFFICE_ENABLED=false \
    --env ONLYOFFICE_JWT_SECRET= \
    --env DJANGO_SECRET_KEY="$DJANGO_SECRET_KEY" \
    "$IMAGE"

http_status='000'
for attempt in $(seq 1 30); do
    http_status="$(curl --silent --output /dev/null --write-out '%{http_code}' \
        "http://127.0.0.1:${PORT}/static/img/favicon.ico" || true)"
    if [ "$http_status" = '200' ]; then
        break
    fi
    if [ "$(docker inspect --format '{{.State.Running}}' "$CONTAINER")" != 'true' ]; then
        docker logs "$CONTAINER" >&2 || true
        exit 1
    fi
    if [ "$attempt" -eq 30 ]; then
        docker logs "$CONTAINER" >&2 || true
        exit 1
    fi
    sleep 1
done

if [ "$http_status" != '200' ]; then
    echo "Docker smoke failed: static endpoint returned HTTP $http_status, expected 200." >&2
    exit 1
fi

if [ "$(docker inspect --format '{{.State.Running}}' "$CONTAINER")" != 'true' ]; then
    docker logs "$CONTAINER" >&2 || true
    exit 1
fi

docker top "$CONTAINER" | grep -E 'daphne.*dtcall\.asgi:application'

set +e
docker run --rm \
    --env DATABASE_ENGINE=postgresql \
    --env DATABASE_HOST=invalid-db-host \
    --env DATABASE_PORT=5432 \
    --env DATABASE_NAME=dtcall \
    --env DATABASE_USER=dtcall_user \
    --env DATABASE_PASSWORD=invalid-password \
    --env DATABASE_CONNECT_TIMEOUT=1 \
    --env DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 \
    --env CSRF_TRUSTED_ORIGINS=http://localhost \
    --env DEBUG=False \
    --env ONLYOFFICE_ENABLED=false \
    --env ONLYOFFICE_JWT_SECRET= \
    --env DJANGO_SECRET_KEY="$DJANGO_SECRET_KEY" \
    "$IMAGE" python manage.py migrate --noinput
migration_status=$?
set -e

if [ "$migration_status" -eq 0 ]; then
    echo 'Docker smoke failed: invalid migration database unexpectedly succeeded.' >&2
    exit 1
fi
