#!/usr/bin/env bash
set -euo pipefail

package="${1:?usage: bootstrap_update_agent.sh PACKAGE.zip}"
deploy_root="${DTCALL_DEPLOY_ROOT:-/opt/dtcall}"
env_file="${DTCALL_UPDATE_ENV_FILE:-${deploy_root}/.env}"
project_name="${DTCALL_COMPOSE_PROJECT_NAME:-dtcall}"

if [[ ! -f "$package" ]]; then
    echo "release package not found: $package" >&2
    exit 1
fi
if [[ ! -f "$env_file" ]]; then
    echo "production environment file not found: $env_file" >&2
    exit 1
fi

staging_dir="$(mktemp -d)"
trap 'rm -rf "$staging_dir"' EXIT
unzip -q "$package" -d "$staging_dir"

version="$(tr -d '\r\n' < "$staging_dir/VERSION")"
if [[ ! "$version" =~ ^[0-9][0-9A-Za-z._-]*$ ]]; then
    echo "invalid package VERSION: $version" >&2
    exit 1
fi

release_dir="${deploy_root}/releases/${version}"
if [[ -e "$release_dir" ]]; then
    echo "release already exists: $release_dir" >&2
    exit 1
fi

mkdir -p "${deploy_root}/releases"
mv "$staging_dir" "$release_dir"
trap - EXIT

ln -sfn "$release_dir" "${deploy_root}/current.next"
mv -Tf "${deploy_root}/current.next" "${deploy_root}/current"

exec docker compose \
    --project-name "$project_name" \
    --env-file "$env_file" \
    -f "${release_dir}/compose/docker-compose.yml" \
    up -d --build
