#!/usr/bin/env bash
set -euo pipefail

package="${1:?usage: bootstrap_update_agent.sh PACKAGE.zip}"
deploy_root="${DTCALL_DEPLOY_ROOT:-/opt/dtcall}"
env_file="${DTCALL_UPDATE_ENV_FILE:-${deploy_root}/.env}"
project_name="${DTCALL_COMPOSE_PROJECT_NAME:-dtcall}"
verify_timeout="${DTCALL_UPDATE_VERIFY_TIMEOUT:-120}"

fail() {
    echo "bootstrap update-agent failed: $*" >&2
    exit 1
}

wait_for_web_container() {
    local container_id=""
    local elapsed=0

    while (( elapsed < verify_timeout )); do
        container_id="$("${compose_command[@]}" "${compose_base_args[@]}" ps -q web 2>/dev/null || true)"
        if [[ -n "$container_id" ]] && [[ "$(docker inspect -f '{{.State.Running}}' "$container_id" 2>/dev/null || true)" == "true" ]]; then
            return 0
        fi
        sleep 2
        ((elapsed += 2))
    done

    fail "web service did not enter the running state within ${verify_timeout}s"
}

verify_running_release() {
    local running_version running_build migration_status

    wait_for_web_container
    running_version="$("${compose_command[@]}" "${compose_base_args[@]}" exec -T web cat /app/VERSION 2>/dev/null || true)"
    running_build="$("${compose_command[@]}" "${compose_base_args[@]}" exec -T web cat /app/BUILD 2>/dev/null || true)"
    running_version="${running_version//$'\r'/}"
    running_version="${running_version//$'\n'/}"
    running_build="${running_build//$'\r'/}"
    running_build="${running_build//$'\n'/}"

    [[ "$running_version" == "$version" ]] || fail "running web VERSION mismatch: expected ${version}, got ${running_version:-missing}"
    [[ "$running_build" == "$build" ]] || fail "running web BUILD mismatch: expected ${build}, got ${running_build:-missing}"

    migration_status="$("${compose_command[@]}" "${compose_base_args[@]}" exec -T web python manage.py showmigrations user --plan 2>&1)" \
        || fail "could not inspect user migrations in running web container"
    grep -Eq '\[X\].*0004_normalize_admin_legacy_timestamps' <<<"$migration_status" \
        || fail "employee timestamp migration 0004_normalize_admin_legacy_timestamps is not applied"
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
[[ -f "$staging_dir/BUILD" ]] || fail "release package is missing BUILD"
[[ -f "$staging_dir/manifest.json" ]] || fail "release package is missing manifest.json"
[[ -f "$staging_dir/compose/docker-compose.yml" ]] || fail "release package is missing Compose configuration"
[[ -f "$staging_dir/checksums.sha256" ]] || fail "release package is missing checksums.sha256"

# Verify using previously installed code and a pinned key, never candidate Python code.
trusted_root="${DTCALL_TRUSTED_VERIFIER_ROOT:-${deploy_root}/current}"
python_bin="${DTCALL_VERIFY_PYTHON:-python3.11}"
[[ -d "$trusted_root/apps/system" ]] || fail "install an independently trusted verifier before first protected deployment"
"$python_bin" -I - "$trusted_root" "$staging_dir" <<'PY' || fail "release signature verification failed"
import pathlib
import sys
trusted, candidate = map(pathlib.Path, sys.argv[1:])
if trusted.resolve() == candidate.resolve():
    raise ValueError("Candidate cannot verify itself")
sys.path.insert(0, str(trusted.resolve()))
from apps.system.release_guard import verify_candidate
verify_candidate(candidate)
PY

(cd "$staging_dir" && sha256sum -c checksums.sha256 --quiet) || fail "release package checksum validation failed"

version="$(tr -d '\r\n' < "$staging_dir/VERSION")"
build="$(tr -d '\r\n' < "$staging_dir/BUILD")"
[[ "$version" =~ ^[0-9][0-9A-Za-z._-]*$ ]] || fail "invalid package VERSION: $version"
[[ "$build" =~ ^[0-9A-Za-z._-]+$ ]] || fail "invalid package BUILD: $build"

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

compose_base_args=(
    --project-name "$project_name"
    --env-file "$env_file"
    -f "${release_dir}/compose/docker-compose.yml"
)
if docker compose version >/dev/null 2>&1; then
    compose_command=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
    compose_command=(docker-compose)
else
    fail "Docker Compose is required"
fi

"${compose_command[@]}" "${compose_base_args[@]}" up -d --build
verify_running_release
ln -sfn "$release_dir" "${deploy_root}/current.next"
mv -Tf "${deploy_root}/current.next" "${deploy_root}/current"
echo "DTCall ${version} (${build}) deployed and verified"
