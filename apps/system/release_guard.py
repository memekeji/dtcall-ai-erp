"""Release-only verification. Development source has no pinned release key."""
import base64
import hashlib
import importlib.machinery
import json
import os
import platform
import re
import sys
from pathlib import Path, PurePosixPath

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

LICENSE_KEY = ''  # Official authorization key, pinned only during release build.
PUBLIC_KEY = ''  # Replaced only in the isolated release staging tree.
PROTECTED_MODULES = (
    'apps/system/release_guard.py',
    'apps/system/deployment.py',
    'apps/system/apps.py',
    'dtcall/settings.py',
    'apps/system/middleware/deployment_license.py',
    'apps/system/deployment_license_views.py',
    'apps/system/management/commands/telemetry.py',
    'apps/spider/management/commands/run_acquisition_worker.py',
    'apps/spider/services/orchestrator.py',
    'apps/ai/services/action_gateway.py',
    'apps/ai/services/knowledge_ingestion.py',
)
MANIFEST = 'PROTECTION_MANIFEST.json'
SIGNATURE = 'PROTECTION_MANIFEST.sig'
MUTABLE_PREFIXES = ('media/', 'staticfiles/', 'logs/', 'backups/', 'runtime/updater/')
DOMAIN = b'dtcall-release-v1\n'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def safe_file(root, relative):
    if not isinstance(relative, str) or '\\' in relative:
        raise ValueError('Invalid release path')
    parts = PurePosixPath(relative)
    if parts.is_absolute() or '..' in parts.parts or ':' in relative or parts.as_posix() != relative:
        raise ValueError('Invalid release path')
    path = root / relative
    if not path.resolve().is_relative_to(root) or any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ValueError('Release symlinks are forbidden')
    if not path.is_file():
        raise ValueError('Missing protected release file: ' + relative)
    return path


def verify_tree(root, public_key, *, check_platform=True, protected_only=False, strict_files=True):
    """Trust the caller's pinned key, never a key supplied by the candidate."""
    root = Path(root).resolve()
    if not public_key:
        raise ValueError('A trusted release public key is required')
    raw = safe_file(root, MANIFEST).read_bytes()
    if len(raw) > 2_000_000:
        raise ValueError('Oversized release manifest')
    manifest = json.loads(raw)
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True))
        signature = base64.b64decode(safe_file(root, SIGNATURE).read_text(encoding='ascii').strip(), validate=True)
        key.verify(signature, DOMAIN + canonical(manifest))
    except (ValueError, InvalidSignature) as exc:
        raise ValueError('Invalid release signature') from exc
    if not isinstance(manifest, dict) or set(manifest) != {'schema', 'method', 'version', 'build', 'python', 'platform', 'machine', 'protected', 'files'}:
        raise ValueError('Invalid release manifest schema')
    if any(not isinstance(manifest[name], str) for name in ('version', 'build', 'python', 'platform', 'machine')):
        raise ValueError('Invalid release identity types')
    if type(manifest['schema']) is not int or manifest['schema'] != 1 or manifest['method'] != 'cython':
        raise ValueError('Unsupported release protection')
    for name in ('VERSION', 'BUILD'):
        if safe_file(root, name).read_text(encoding='utf-8').strip() != manifest[name.lower()]:
            raise ValueError('Release identity mismatch: ' + name)
    if check_platform and (manifest['python'] != sys.implementation.cache_tag or manifest['platform'] != sys.platform
                           or manifest['machine'].lower() != platform.machine().lower()):
        raise ValueError('Release Python ABI or platform mismatch')
    protected, files = manifest['protected'], manifest['files']
    if not isinstance(protected, dict) or set(protected) != set(PROTECTED_MODULES) or not isinstance(files, dict):
        raise ValueError('Incomplete release protection coverage')
    if not {'VERSION', 'BUILD'} <= files.keys():
        raise ValueError('Unsigned release identity files')
    for source, artifact in protected.items():
        binary = safe_file(root, artifact)
        if not artifact.startswith(source[:-3] + '.') or not artifact.endswith(('.so', '.pyd')) or artifact not in files:
            raise ValueError('Invalid protected extension path')
        if check_platform and not any(binary.name == Path(source).stem + suffix for suffix in importlib.machinery.EXTENSION_SUFFIXES):
            raise ValueError('Protected extension ABI mismatch')
        source_path = root / source
        if (any(source_path.with_suffix(suffix).exists() for suffix in ('.py', '.pyc', '.pyo', '.c', '.cpp', '.bak', '.old'))
                or any(source_path.parent.glob(source_path.name + '.*'))):
            raise ValueError('Protected source or build output leaked: ' + source)
        cache = source_path.parent / '__pycache__'
        if cache.exists() and any(cache.glob(source_path.stem + '.*')):
            raise ValueError('Protected bytecode leaked: ' + source)
    if strict_files and not protected_only:
        entries = list(root.rglob('*'))
        if any(path.is_symlink() for path in entries):
            raise ValueError('Release symlinks are forbidden')
        actual = {p.relative_to(root).as_posix() for p in entries if p.is_file() and '__pycache__' not in p.parts
                  and p.relative_to(root).as_posix() not in {MANIFEST, SIGNATURE, 'checksums.sha256'}
                  and not p.relative_to(root).as_posix().startswith(MUTABLE_PREFIXES)}
        if not actual <= files.keys():
            raise ValueError('Unsealed files in release tree')
    for relative, checksum in files.items():
        if not isinstance(checksum, str) or not re.fullmatch('[a-f0-9]{64}', checksum):
            raise ValueError('Invalid release checksum')
        if protected_only and relative not in {*protected.values(), 'VERSION', 'BUILD'}:
            continue
        path = safe_file(root, relative)
        if sha256(path) != checksum:
            raise ValueError('Release integrity mismatch: ' + relative)
    return manifest


def verify_candidate(root):
    key = PUBLIC_KEY
    if not key:
        path = os.environ.get('DTCALL_RELEASE_PUBLIC_KEY_FILE', '')
        if not path:
            raise ValueError('First protected install requires an independently trusted release public-key file')
        key = Path(path).read_text(encoding='ascii').strip()
    return verify_tree(root, key)


def remove_legacy_sources(root):
    root = Path(root).resolve()
    for relative in PROTECTED_MODULES:
        source = root / relative
        for suffix in ('.py', '.pyc', '.pyo', '.c', '.cpp', '.bak', '.old'):
            source.with_suffix(suffix).unlink(missing_ok=True)
        cache = source.parent / '__pycache__'
        if cache.is_dir():
            for path in cache.glob(source.stem + '.*'):
                path.unlink()


def verify_runtime(root, *, full=False):
    if PUBLIC_KEY:
        # Full package verification at startup/update; signed core binaries on each protected operation.
        return verify_tree(root, PUBLIC_KEY, protected_only=not full, strict_files=False)
    if (Path(root) / MANIFEST).exists() or (Path(root) / SIGNATURE).exists():
        raise ValueError('Protected release loaded a development verifier')
    return None
