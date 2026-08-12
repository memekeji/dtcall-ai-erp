#!/usr/bin/env bash
set -euo pipefail

package="${1:?usage: bootstrap_update_agent.sh PACKAGE.zip}"
deploy_root="${DTCALL_DEPLOY_ROOT:-/opt/dtcall}"
env_file="${DTCALL_UPDATE_ENV_FILE:-${deploy_root}/.env}"
project_name="${DTCALL_COMPOSE_PROJECT_NAME:-dtcall}"

fail() {
    echo "bootstrap update-agent failed: $*" >&2
    exit 1
}

[[ "${EUID}" -eq 0 ]] || fail "please run this script with sudo"
command -v unzip >/dev/null 2>&1 || fail "unzip is required"
command -v docker >/dev/null 2>&1 || fail "docker is required"
command -v sha256sum >/dev/null 2>&1 || fail "sha256sum is required"
[[ "$deploy_root" = /* ]] || fail "DTCALL_DEPLOY_ROOT must be an absolute path"

if [[ "$package" != /* ]]; then
    package="$(cd "$(dirname "$package")" && pwd)/$(basename "$package")"
fi

[[ -f "$package" ]] || fail "release package not found: $package"
[[ -f "$env_file" ]] || fail "production environment file not found: $env_file"

# Reject unsafe ZIP member names before extracting an untrusted release archive.
while IFS= read -r entry; do
    case "$entry" in
        /*|../*|*/../*|*/..)
            fail "unsafe ZIP member path: $entry"
            ;;
    esac
done < <(unzip -Z1 "$package")

staging_dir="$(mktemp -d)"
cleanup() {
    [[ -z "${staging_dir:-}" ]] || rm -rf "$staging_dir"
}
trap cleanup EXIT
unzip -q "$package" -d "$staging_dir"

[[ -f "$staging_dir/VERSION" ]] || fail "release package is missing VERSION"
[[ -f "$staging_dir/manifest.json" ]] || fail "release package is missing manifest.json"
[[ -f "$staging_dir/compose/docker-compose.yml" ]] || fail "release package is missing Compose configuration"
[[ -f "$staging_dir/checksums.sha256" ]] || fail "release package is missing checksums.sha256"

(cd "$staging_dir" && sha256sum -c checksums.sha256 --quiet) || fail "release package checksum validation failed"

version="$(tr -d '\r\n' < "$staging_dir/VERSION")"
[[ "$version" =~ ^[0-9][0-9A-Za-z._-]*$ ]] || fail "invalid package VERSION: $version"

release_dir="${deploy_root}/releases/${version}"
mkdir -p "${deploy_root}/releases"

if [[ -e "$release_dir" ]]; then
    # Reusing an identical release makes retries safe without overwriting files.
    [[ -f "$release_dir/VERSION" ]] || fail "existing release is incomplete: $release_dir"
    [[ "$(tr -d '\r\n' < "$release_dir/VERSION")" == "$version" ]] || fail "release directory belongs to another version: $release_dir"
    cmp -s "$staging_dir/checksums.sha256" "$release_dir/checksums.sha256" || fail "existing release content differs from the package"
else
    mv "$staging_dir" "$release_dir"
    staging_dir=""
fi

ln -sfn "$release_dir" "${deploy_root}/current.next"
mv -Tf "${deploy_root}/current.next" "${deploy_root}/current"

compose_args=(
    --project-name "$project_name"
    --env-file "$env_file"
    -f "${release_dir}/compose/docker-compose.yml"
    up -d --build
)
if docker compose version >/dev/null 2>&1; then
    exec docker compose "${compose_args[@]}"
fi
if command -v docker-compose >/dev/null 2>&1; then
    exec docker-compose "${compose_args[@]}"
fi
fail "Docker Compose is required"
