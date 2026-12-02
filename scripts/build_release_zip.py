#!/usr/bin/env python3
"""Build a DTCall offline update ZIP from committed files."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_RELEASE_PREFIXES = (
    'go-react-mysql-rewrite/',
    '_recovery_go_react_rewrite/',
    '官网-独立项目/',
    'docs/plans/',
    '.merge-backup/',
    '.agents/',
)
EXCLUDED_RELEASE_FILES = {
    'erp51mimu',
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--build', required=True)
    parser.add_argument('--channel', default='stable')
    parser.add_argument('--platform', default='linux-docker-x64')
    parser.add_argument('--min-supported-version', default='')
    parser.add_argument('--force-update', action='store_true')
    parser.add_argument('--compose-file', type=Path, default=ROOT / 'docker-compose.yml')
    parser.add_argument('--env-example', type=Path, default=ROOT / '.env.example')
    parser.add_argument('--release-notes-file', type=Path)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'dist' / 'releases')
    parser.add_argument('--image-archive', action='append', type=Path, default=[])
    return parser.parse_args()


def git_files() -> list[Path]:
    result = subprocess.run(
        ['git', 'ls-files', '-z'], cwd=ROOT, check=True, capture_output=True
    )
    return [Path(item) for item in result.stdout.decode().split('\0') if item]


def is_python_release_file(relative: str | Path) -> bool:
    """Keep only files that belong to the Django/Python distribution."""
    path = Path(relative).as_posix()
    return (
        path not in EXCLUDED_RELEASE_FILES
        and not any(path.startswith(prefix) for prefix in EXCLUDED_RELEASE_PREFIXES)
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf-8', newline='\n')


def copy_project(target: Path) -> None:
    for relative in git_files():
        if not is_python_release_file(relative):
            continue
        source = ROOT / relative
        destination = target / relative
        if source.is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)


def copy_voice_models(target: Path) -> None:
    root = ROOT / 'runtime' / 'voice'
    manifest_path = root / 'models.json'
    if not manifest_path.is_file():
        raise ValueError('Offline voice models are required: run python manage.py setup_voice before packaging')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if not manifest.get('files'):
        raise ValueError('Offline voice model manifest is empty')
    for name, checksum in manifest['files'].items():
        source = (root / name).resolve()
        if not source.is_relative_to(root.resolve()) or not source.is_file() or sha256(source) != checksum:
            raise ValueError(f'Offline voice model verification failed: {name}')
        destination = target / 'runtime' / 'voice' / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    shutil.copy2(manifest_path, target / 'runtime' / 'voice' / 'models.json')


def compose_content(path: Path) -> str:
    content = path.read_text(encoding='utf-8')
    return content.replace('build: .', 'build: ..')


def shell_scripts() -> dict[str, str]:
    return {
        'install.sh': '#!/usr/bin/env bash\nset -euo pipefail\n\npackage="${1:?usage: install.sh PACKAGE.zip}"\nexec bash "$(dirname "$0")/bootstrap_update_agent.sh" "$package"\n',
        'update.sh': '#!/usr/bin/env bash\nset -euo pipefail\n\npackage="${1:?usage: update.sh PACKAGE.zip}"\nexec bash "$(dirname "$0")/bootstrap_update_agent.sh" "$package"\n',
        'rollback.sh': '#!/usr/bin/env bash\nset -euo pipefail\nroot="$(cd "$(dirname "$0")/.." && pwd)"\npython "$root/manage.py" rollback_update\n',
        'baota_update.sh': '''#!/usr/bin/env bash
set -euo pipefail

package="${1:?usage: baota_update.sh PACKAGE.zip}"
project_root="${DTCALL_BAOTA_PROJECT_ROOT:-/www/wwwroot/dtcall}"
python_bin="${DTCALL_BAOTA_PYTHON:-/www/server/pyporject_evn/dtcall/bin/python}"
env_file="${DTCALL_BAOTA_ENV_FILE:-${project_root}/.env}"
backup_root="${DTCALL_BAOTA_BACKUP_ROOT:-${project_root}/../dtcall-update-backups}"
web_user="${DTCALL_BAOTA_WEB_USER:-}"

fail() {
    echo "Baota update failed: $*" >&2
    exit 1
}

[[ "${EUID}" -eq 0 ]] || fail "please run this script as root in the Baota terminal"
command -v rsync >/dev/null 2>&1 || fail "rsync is required"
[[ "$project_root" = /* ]] || fail "DTCALL_BAOTA_PROJECT_ROOT must be an absolute path"
[[ -d "$project_root" && -f "$project_root/manage.py" ]] || fail "invalid project root: $project_root"
[[ -x "$python_bin" ]] || fail "Python environment not found: $python_bin"
[[ -f "$package" ]] || fail "release package not found: $package"
[[ -f "$env_file" ]] || fail "environment file not found: $env_file"
ownership=()
manage=("$python_bin" manage.py)
if [[ -n "$web_user" ]]; then
    [[ "$web_user" =~ ^[a-z_][a-z0-9_-]*$ && "$(id -u "$web_user")" != 0 ]] || fail "invalid non-root Web user"
    ownership=("--chown=$web_user:$(id -gn "$web_user")")
    manage=(sudo -u "$web_user" -- "$python_bin" manage.py)
fi

staging_dir="$(mktemp -d)"
cleanup() {
    rm -rf "$staging_dir"
}
trap cleanup EXIT

# Use Python's ZIP implementation so UTF-8 Chinese asset paths retain their names.
"$python_bin" - "$package" "$staging_dir" <<'PY' || fail "release package validation failed"
import hashlib
import pathlib
import sys
import zipfile

package = pathlib.Path(sys.argv[1]).resolve()
destination = pathlib.Path(sys.argv[2]).resolve()

try:
    with zipfile.ZipFile(package) as archive:
        members = archive.infolist()
        for member in members:
            member_path = pathlib.PurePosixPath(member.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ValueError(f"unsafe ZIP member path: {member.filename}")
            target = (destination / pathlib.Path(*member_path.parts)).resolve()
            if target != destination and destination not in target.parents:
                raise ValueError(f"unsafe ZIP member path: {member.filename}")
        archive.extractall(destination)

    manifest_path = destination / "checksums.sha256"
    if not (destination / "VERSION").is_file():
        raise ValueError("release package is missing VERSION")
    if not (destination / "BUILD").is_file():
        raise ValueError("release package is missing BUILD")
    if not manifest_path.is_file():
        raise ValueError("release package is missing checksums.sha256")

    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        expected, relative = line.split("  ", 1)
        file_path = (destination / pathlib.PurePosixPath(relative)).resolve()
        if destination not in file_path.parents or not file_path.is_file():
            raise ValueError(f"release package checksum entry is missing: {relative}")
        digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
        if digest != expected:
            raise ValueError(f"release package checksum mismatch: {relative}")
except (OSError, ValueError, zipfile.BadZipFile) as exc:
    print(exc, file=sys.stderr)
    sys.exit(1)
PY

version="$(tr -d '\\r\\n' < "$staging_dir/VERSION")"
build="$(tr -d '\\r\\n' < "$staging_dir/BUILD")"
[[ -n "$version" && -n "$build" ]] || fail "release VERSION or BUILD is empty"

timestamp="$(date +%Y%m%d_%H%M%S)"
backup_dir="${backup_root}/${timestamp}_${version}"
mkdir -p "$backup_dir"

# Preserve mutable deployment data and retain a source snapshot before replacement.
rsync -a \\
    --exclude '.env' --exclude 'media/' --exclude 'runtime/' \\
    --exclude 'staticfiles/' --exclude 'logs/' --exclude '__pycache__/' \\
    "$project_root/" "$backup_dir/application/"

# Django loads .env using its own KEY=VALUE parser. Do not source this file in
# Bash: application .env files can contain non-Shell metadata or Windows CRLF.

cd "$project_root"
if backup_result="$("${manage[@]}" shell -c 'from apps.system.update_center_service import backup_database; result = backup_database(); assert result.get("success") and result.get("size_bytes"), result; print(result.get("file"))' 2>&1)"; then
    backup_status="completed"
else
    fail "Database backup failed; no application files were replaced: $backup_result"
fi

# Install required runtimes before replacing the running application's source.
"$python_bin" -m pip install -r "$staging_dir/requirements.txt"
if ! command -v ffmpeg >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || fail "ffmpeg is required for offline speech recognition"
    apt-get update && apt-get install -y ffmpeg
fi

rsync -a "${ownership[@]}" \\
    --exclude '.env' --exclude 'media/' --exclude 'runtime/' \\
    --exclude 'staticfiles/' --exclude 'logs/' --exclude '__pycache__/' \\
    --exclude 'backups/' --exclude '*.sqlite3*' --exclude '*.pid' \\
    --exclude '.git/' "$staging_dir/" "$project_root/"

mkdir -p "$project_root/runtime/voice"
rsync -a "${ownership[@]}" "$staging_dir/runtime/voice/" "$project_root/runtime/voice/"

# Apply the release application's migrations that are required by the current
# cross-module schema. The customer order migration depends on contract 0011.
"${manage[@]}" migrate contract --noinput
"${manage[@]}" migrate customer --noinput
# A previous release may have created approval_id before its migration record
# was written. Verify the complete MySQL structure before recording 0007.
"${manage[@]}" repair_finance_expense_schema --record-migration
"${manage[@]}" migrate finance --noinput
"${manage[@]}" repair_finance_expense_schema --check

# Repair the explicitly verified department schema drift before anything else.
# This command never scans or changes migrations from other applications.
"${manage[@]}" repair_department_schema --record-migration
"${manage[@]}" repair_department_schema --check
# Include migrations from AI and every other shipped application before reload.
"${manage[@]}" migrate --noinput
"${manage[@]}" init_permissions
"${manage[@]}" init_menus --keep-extra
"${manage[@]}" ensure_default_flows
"${manage[@]}" collectstatic --noinput
"${manage[@]}" check --deploy

department_migrations="$("${manage[@]}" showmigrations department --plan)"
grep -Eq '\\[X\\].*0003_department_normalized_name_unique' <<<"$department_migrations" \\
    || fail "department migration 0003_department_normalized_name_unique is not applied"
"${manage[@]}" repair_department_schema --check
employee_migrations="$("${manage[@]}" showmigrations user --plan)"
grep -Eq '\\[X\\].*0004_normalize_admin_legacy_timestamps' <<<"$employee_migrations" \\
    || fail "employee migration 0004_normalize_admin_legacy_timestamps is not applied"
customer_migrations="$("${manage[@]}" showmigrations customer --plan)"
grep -Eq '\\[X\\].*0010_customerorder_order_type_and_supplier' <<<"$customer_migrations" \\
    || fail "customer migration 0010_customerorder_order_type_and_supplier is not applied"
grep -Eq '\\[X\\].*0011_customer_name_unique' <<<"$customer_migrations" \\
    || fail "customer migration 0011_customer_name_unique is not applied"
grep -Eq '\\[X\\].*0012_customerorder_expiry_date_and_more' <<<"$customer_migrations" \\
    || fail "customer migration 0012_customerorder_expiry_date_and_more is not applied"
finance_migrations="$("${manage[@]}" showmigrations finance --plan)"
grep -Eq '\\[X\\].*0007_expense_approval' <<<"$finance_migrations" \\
    || fail "finance migration 0007_expense_approval is not applied"
grep -Eq '\\[X\\].*0011_accountspayable_purchase_contract_id' <<<"$finance_migrations" \\
    || fail "finance migration 0011_accountspayable_purchase_contract_id is not applied"

echo "DTCall ${version} (${build}) files and migrations applied"
echo "Source backup: ${backup_dir}/application"
echo "Database backup (${backup_status}): ${backup_result##*$'\\n'}"
echo "Restart this specific Baota Python project in the panel; no Gunicorn process was signalled."
''',
    }


def build_package(args: argparse.Namespace) -> Path:
    if args.platform != 'linux-docker-x64':
        raise SystemExit('only linux-docker-x64 is supported')
    if not args.compose_file.is_file():
        raise SystemExit(f'compose file not found: {args.compose_file}')
    if not args.env_example.is_file():
        raise SystemExit(f'env example not found: {args.env_example}')

    version = args.version.strip().lstrip('v')
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f'dtcall-release-{version}-linux-x86_64.zip'

    with tempfile.TemporaryDirectory(prefix='dtcall-release-') as temporary:
        stage = Path(temporary)
        copy_project(stage)
        copy_voice_models(stage)
        write_text(stage / 'VERSION', version + '\n')
        write_text(stage / 'BUILD', args.build.strip() + '\n')
        write_text(stage / 'compose' / 'docker-compose.yml', compose_content(args.compose_file))
        write_text(stage / 'compose' / '.env.example', args.env_example.read_text(encoding='utf-8'))

        notes = ''
        if args.release_notes_file:
            notes = args.release_notes_file.read_text(encoding='utf-8')
        write_text(
            stage / 'release-notes.md',
            notes or (
                f'# DTCall {version}\n\n'
                f'Build: {args.build}\n\n'
                '## 部署说明\n\n'
                '上传并解压不会自动执行数据库迁移。宝塔 Gunicorn 部署必须执行包内 '
                '`scripts/baota_update.sh`，或在项目目录运行 `python manage.py migrate --noinput`，'
                '确认 `customer.0012_customerorder_expiry_date_and_more` 显示 `[X]` 后再重启 Web。\n'
            ),
        )

        images = []
        for image_archive in args.image_archive:
            if not image_archive.is_file():
                raise SystemExit(f'image archive not found: {image_archive}')
            destination = stage / 'images' / image_archive.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(image_archive, destination)
            images.append({'file': f'images/{image_archive.name}', 'sha256': sha256(destination)})

        manifest = {
            'version': version,
            'build': args.build,
            'channel': args.channel,
            'platform': args.platform,
            'package_file': output.name,
            'package_size': 0,
            'package_sha256': '',
            'min_supported_version': args.min_supported_version,
            'force_update': args.force_update,
            'published_at': datetime.now(timezone.utc).isoformat(),
            'release_notes': 'release-notes.md',
            'images': images,
            'compose_files': ['compose/docker-compose.yml'],
        }
        write_text(stage / 'manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')

        for name, content in shell_scripts().items():
            path = stage / 'scripts' / name
            write_text(path, content)
            if hasattr(path, 'chmod'):
                path.chmod(0o755)

        checksums = []
        for path in sorted(stage.rglob('*')):
            if path.is_file() and path.name != 'checksums.sha256':
                checksums.append(f'{sha256(path)}  {path.relative_to(stage).as_posix()}')
        write_text(stage / 'checksums.sha256', '\n'.join(checksums) + '\n')

        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(stage.rglob('*')):
                if path.is_file():
                    archive_name = path.relative_to(stage).as_posix()
                    archive.write(path, archive_name)
                    mode = 0o100755 if archive_name.startswith('scripts/') else 0o100644
                    archive.getinfo(archive_name).external_attr = mode << 16

    print(output)
    print(f'sha256={sha256(output)}')
    return output


if __name__ == '__main__':
    build_package(parse_args())
