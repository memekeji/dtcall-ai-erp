#!/usr/bin/env python3
"""Build a Docker-compatible DTCall offline update ZIP from committed files."""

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


def compose_content(path: Path) -> str:
    content = path.read_text(encoding='utf-8')
    return content.replace('build: .', 'build: ..')


def shell_scripts() -> dict[str, str]:
    return {
        'install.sh': '#!/usr/bin/env bash\nset -euo pipefail\n\npackage="${1:?usage: install.sh PACKAGE.zip}"\nexec bash "$(dirname "$0")/bootstrap_update_agent.sh" "$package"\n',
        'update.sh': '#!/usr/bin/env bash\nset -euo pipefail\n\npackage="${1:?usage: update.sh PACKAGE.zip}"\nexec bash "$(dirname "$0")/bootstrap_update_agent.sh" "$package"\n',
        'rollback.sh': '#!/usr/bin/env bash\nset -euo pipefail\nroot="$(cd "$(dirname "$0")/.." && pwd)"\npython "$root/manage.py" rollback_update\n',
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
        write_text(stage / 'VERSION', version + '\n')
        write_text(stage / 'BUILD', args.build.strip() + '\n')
        write_text(stage / 'compose' / 'docker-compose.yml', compose_content(args.compose_file))
        write_text(stage / 'compose' / '.env.example', args.env_example.read_text(encoding='utf-8'))

        notes = ''
        if args.release_notes_file:
            notes = args.release_notes_file.read_text(encoding='utf-8')
        write_text(stage / 'release-notes.md', notes or f'# DTCall {version}\n\nBuild: {args.build}\n')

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
