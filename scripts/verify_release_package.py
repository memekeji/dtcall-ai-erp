"""Verify signed DTCall delivery ZIPs without executing candidate code."""
import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from apps.system.release_guard import sha256, verify_tree


def verify_package(package, public_key, version, build, *, notes=None):
    with tempfile.TemporaryDirectory(prefix='dtcall-verify-') as temporary:
        root = Path(temporary)
        names = set()
        with zipfile.ZipFile(package) as archive:
            for member in archive.infolist():
                name = member.filename
                path = PurePosixPath(name)
                if (not name or name in names or path.is_absolute() or '..' in path.parts
                        or chr(92) in name or ':' in name or path.as_posix() != name.rstrip('/')
                        or ((member.external_attr >> 16) & 0o170000) == 0o120000):
                    raise ValueError('Unsafe or duplicate ZIP entry: ' + name)
                names.add(name)
                target = root / path
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(member) as source, target.open('wb') as output:
                        shutil.copyfileobj(source, output)
        signed = verify_tree(root, public_key, check_platform=False)
        manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
        if (signed['version'] != version or signed['build'] != build
                or manifest.get('version') != version or manifest.get('build') != build
                or signed['python'] != 'cpython-311' or signed['platform'] != 'linux'
                or signed['machine'].lower() != 'x86_64'):
            raise ValueError('Package version, BUILD or platform mismatch')
        files = {p.relative_to(root).as_posix(): p for p in root.rglob('*') if p.is_file()}
        checksums = {}
        for line in (root / 'checksums.sha256').read_text(encoding='utf-8').splitlines():
            digest, name = line.split('  ', 1)
            if name in checksums:
                raise ValueError('Duplicate checksum entry')
            checksums[name] = digest
        if set(files) - {'checksums.sha256'} != set(checksums):
            raise ValueError('Checksum list does not cover package files')
        if any(sha256(files[name]) != digest for name, digest in checksums.items()):
            raise ValueError('Package checksum mismatch')
        voice = json.loads((root / 'runtime/voice/models.json').read_text(encoding='utf-8')).get('files')
        if not isinstance(voice, dict) or not voice or any(
                checksums.get('runtime/voice/' + name) != digest for name, digest in voice.items()):
            raise ValueError('Offline voice model checksum mismatch')
        packaged_notes = (root / 'release-notes.md').read_text(encoding='utf-8').strip()
        if not packaged_notes or (notes is not None and packaged_notes != notes):
            raise ValueError('Empty or mismatched release notes')
        if not (root / 'compose/docker-compose.yml').is_file():
            raise ValueError('Missing Compose configuration')
        return signed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--release-public-key-file', type=Path, required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--build', required=True)
    args = parser.parse_args()
    verify_package(args.package, args.release_public_key_file.read_text(encoding='ascii').strip(), args.version, args.build)
    print('Release signature, VERSION, BUILD, file checksums and voice models verified')


if __name__ == '__main__':
    main()
