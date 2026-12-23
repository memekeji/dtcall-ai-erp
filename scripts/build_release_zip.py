#!/usr/bin/env python3
"""Build a DTCall offline update ZIP from committed files."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
EXCLUDED_RELEASE_PREFIXES = (
    'go-react-mysql-rewrite/',
    '_recovery_go_react_rewrite/',
    '官网-独立项目/',
    'dist/releases/',
    'docs/plans/',
    '.merge-backup/',
    '.agents/',
)
EXCLUDED_RELEASE_FILES = {
    'erp51mimu',
    'AGENTS.md',
    'RELEASE_PROTECTION.md',
    'requirements-release.txt',
    'scripts/generate_release_key.py',
    'scripts/verify_release_package.py',
    'scripts/publish_official_release.py',
    'scripts/build_release_zip.py',
    'scripts/release_protection.py',
    'apps/system/tests_commercial_license.py',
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
    parser.add_argument('--license-public-key-file', type=Path, required=True, help='经官网运维核对的 Ed25519 公钥文件')
    parser.add_argument('--release-signing-key-file', type=Path, required=True, help='受控发布环境中的 Ed25519 私钥文件；不进入发行物')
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
        and not (path.startswith('scripts/') and Path(path).name.startswith('test_'))
        and not path.startswith('.github/')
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


def bundle_license_public_key(source: Path, stage: Path) -> None:
    text = source.read_text(encoding='ascii').strip()
    key = base64.b64decode(text, validate=True)
    if len(key) != 32 or base64.b64encode(key).decode('ascii') != text:
        raise ValueError('发行包需要标准 Base64 格式的 Ed25519 公钥')
    write_text(stage / 'LICENSE_PUBLIC_KEY', text + '\n')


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
    return content.replace('build: .', 'build:\n      context: ..\n      dockerfile: Dockerfile.release')


def shell_scripts() -> dict[str, str]:
    return {
        'install.sh': '#!/usr/bin/env bash\nset -euo pipefail\n\npackage="${1:?usage: install.sh PACKAGE.zip}"\nexec bash "$(dirname "$0")/bootstrap_update_agent.sh" "$package"\n',
        'update.sh': '#!/usr/bin/env bash\nset -euo pipefail\n\npackage="${1:?usage: update.sh PACKAGE.zip}"\nexec bash "$(dirname "$0")/bootstrap_update_agent.sh" "$package"\n',
        'rollback.sh': '#!/usr/bin/env bash\nset -euo pipefail\nroot="$(cd "$(dirname "$0")/.." && pwd)"\npython "$root/manage.py" rollback_update\n',
        'baota_update.sh': '''#!/usr/bin/env bash
set -euo pipefail

package="${1:?usage: baota_update.sh PACKAGE.zip}"
project_root="${DTCALL_BAOTA_PROJECT_ROOT:-/www/wwwroot/dtcall}"
trusted_root="${DTCALL_TRUSTED_VERIFIER_ROOT:-$project_root}"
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
"$python_bin" -I - "$package" "$staging_dir" "$trusted_root" <<'PY' || fail "release package validation failed"
import hashlib
import pathlib
import sys
import zipfile

package = pathlib.Path(sys.argv[1]).resolve()
destination = pathlib.Path(sys.argv[2]).resolve()
trusted = pathlib.Path(sys.argv[3]).resolve()

try:
    if trusted == destination or trusted.is_relative_to(destination):
        raise ValueError("Candidate cannot verify itself")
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

    sys.path.insert(0, str(trusted))
    from apps.system.release_guard import verify_candidate
    verify_candidate(destination)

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
pip_log="${project_root}/runtime/updater/baota/pip-$(date +%Y%m%d_%H%M%S).log"
mkdir -p "$(dirname "$pip_log")"
"$python_bin" -m pip install --disable-pip-version-check --no-input \\
    --index-url https://mirrors.aliyun.com/pypi/simple/ --upgrade pip setuptools wheel \\
    >>"$pip_log" 2>&1 || echo "pip bootstrap upgrade failed; continuing" >>"$pip_log"
"$python_bin" -m pip install --disable-pip-version-check --no-input \\
    --index-url https://mirrors.aliyun.com/pypi/simple/ --timeout 30 --retries 3 --prefer-binary \\
    -r "$staging_dir/requirements.txt" >>"$pip_log" 2>&1 || \\
    "$python_bin" -m pip install --disable-pip-version-check --no-input \\
        --index-url https://mirrors.aliyun.com/pypi/simple/ --timeout 30 --retries 3 --prefer-binary \\
        -r "$staging_dir/requirements.txt" >>"$pip_log" 2>&1 || \\
    fail "Python dependency install failed; see $pip_log"
if ! command -v ffmpeg >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || fail "ffmpeg is required for offline speech recognition"
    apt-get update && apt-get install -y ffmpeg
fi

"$python_bin" -I - "$trusted_root" "$project_root" <<'PY' || fail "protected source cleanup failed"
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(sys.argv[1]).resolve()))
from apps.system.release_guard import remove_legacy_sources
remove_legacy_sources(sys.argv[2])
PY

rsync -a "${ownership[@]}" \\
    --exclude '.env' --exclude 'media/' --exclude 'runtime/' \\
    --exclude 'staticfiles/' --exclude 'logs/' --exclude '__pycache__/' \\
    --exclude 'backups/' --exclude '*.sqlite3*' --exclude '*.pid' \\
    --exclude '.git/' "$staging_dir/" "$project_root/"

mkdir -p "$project_root/runtime/voice"
rsync -a "${ownership[@]}" "$staging_dir/runtime/voice/" "$project_root/runtime/voice/"

# Apply the checked migration graph and record the schema version before restart.
"${manage[@]}" prepare_database
"${manage[@]}" ensure_default_flows
"${manage[@]}" collectstatic --noinput
"${manage[@]}" check --deploy

department_migrations="$("${manage[@]}" showmigrations department --plan)"
grep -Eq '\\[X\\].*0003_department_normalized_name_unique' <<<"$department_migrations" \\
    || fail "department migration 0003_department_normalized_name_unique is not applied"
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
    import platform
    if sys.platform != 'linux' or platform.machine().lower() != 'x86_64' or sys.version_info[:2] != (3, 11):
        raise SystemExit('Official releases require CPython 3.11 on Linux x86_64')
    if args.platform != 'linux-docker-x64':
        raise SystemExit('only linux-docker-x64 is supported')
    if args.image_archive:
        raise SystemExit('Protected releases rebuild Docker images from the signed compiled tree; arbitrary image archives are forbidden')
    if not args.compose_file.is_file():
        raise SystemExit(f'compose file not found: {args.compose_file}')
    if not args.env_example.is_file():
        raise SystemExit(f'env example not found: {args.env_example}')

    version = args.version.strip().lstrip('v')
    build = args.build.strip()
    if not build:
        raise SystemExit('BUILD cannot be empty')
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f'dtcall-release-{version}-linux-x86_64.zip'
    if output.exists():
        raise SystemExit(f'refusing to overwrite existing release: {output}')

    with tempfile.TemporaryDirectory(prefix='dtcall-release-') as temporary:
        stage = Path(temporary)
        copy_project(stage)
        # The delivery tree contains no secrets; preserve signed example configuration in Docker context.
        write_text(stage / '.dockerignore', '.env\n.env.*\n.git/\ndist/\nmedia/\nstaticfiles/\nlogs/\nbackups/\n.venv/\n.release-venv/\n__pycache__/\n')
        if args.license_public_key_file:
            bundle_license_public_key(args.license_public_key_file, stage)
        copy_voice_models(stage)
        write_text(stage / 'VERSION', version + '\n')
        write_text(stage / 'BUILD', build + '\n')
        write_text(stage / 'compose' / 'docker-compose.yml', compose_content(args.compose_file))
        write_text(stage / 'Dockerfile.release', (ROOT / 'Dockerfile.release').read_text(encoding='utf-8'))
        write_text(stage / 'compose' / '.env.example', args.env_example.read_text(encoding='utf-8'))

        notes = ''
        if args.release_notes_file:
            notes = args.release_notes_file.read_text(encoding='utf-8')
        write_text(
            stage / 'release-notes.md',
            notes or (
                f'# DTCall {version}\n\n'
                f'Build: {build}\n\n'
                '## 部署说明\n\n'
                '上传并解压不会自动执行数据库迁移。宝塔 Gunicorn 部署必须执行包内 '
                '`scripts/baota_update.sh`，或在项目目录运行 `python manage.py prepare_database`，'
                '确认 `customer.0012_customerorder_expiry_date_and_more` 显示 `[X]` 后再重启 Web。\n'
            ),
        )

        manifest = {
            'version': version,
            'build': build,
            'channel': args.channel,
            'platform': args.platform,
            'package_file': output.name,
            'package_size': 0,
            'package_sha256': '',
            'min_supported_version': args.min_supported_version,
            'force_update': args.force_update,
            'published_at': datetime.now(timezone.utc).isoformat(),
            'release_notes': 'release-notes.md',
            'images': [],
            'compose_files': ['compose/docker-compose.yml'],
        }
        write_text(stage / 'manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')

        for name, content in shell_scripts().items():
            path = stage / 'scripts' / name
            write_text(path, content)
            if hasattr(path, 'chmod'):
                path.chmod(0o755)

        from scripts.release_protection import load_private_key, protect_tree, public_text
        from scripts.verify_release_package import verify_package
        license_key = args.license_public_key_file.read_text(encoding='ascii').strip()
        signing_key = load_private_key(args.release_signing_key_file)
        protect_tree(stage, signing_key, version, build, license_key)

        checksums = []
        for path in sorted(stage.rglob('*')):
            if path.is_file() and path.name != 'checksums.sha256':
                checksums.append(f'{sha256(path)}  {path.relative_to(stage).as_posix()}')
        write_text(stage / 'checksums.sha256', '\n'.join(checksums) + '\n')

        temporary_output = output.with_suffix('.zip.tmp')
        with zipfile.ZipFile(temporary_output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(stage.rglob('*')):
                if path.is_file():
                    archive_name = path.relative_to(stage).as_posix()
                    archive.write(path, archive_name)
                    mode = 0o100755 if archive_name.startswith('scripts/') else 0o100644
                    archive.getinfo(archive_name).external_attr = mode << 16

        verify_package(temporary_output, public_text(signing_key), version, build)
        temporary_output.replace(output)

    print(output)
    print(f'sha256={sha256(output)}')
    return output


if __name__ == '__main__':
    build_package(parse_args())
