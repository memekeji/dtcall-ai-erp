"""Compile release staging only; never call this on a developer checkout."""
from __future__ import annotations

import argparse
import base64
import importlib.machinery
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from apps.system.release_guard import PROTECTED_MODULES, MUTABLE_PREFIXES, MANIFEST, SIGNATURE, DOMAIN, canonical, sha256, verify_tree


def load_private_key(path):
    """Read a local/BuildKit secret file; never take secret values in argv."""
    try:
        key_path = Path(path)
        if os.name != 'nt' and key_path.stat().st_mode & 0o077:
            raise ValueError('Release signing key file must be owner-only (chmod 600)')
        return Ed25519PrivateKey.from_private_bytes(base64.b64decode(key_path.read_text(encoding='ascii').strip(), validate=True))
    except (OSError, ValueError) as exc:
        raise ValueError('A valid Base64 Ed25519 release private-key file is required') from exc


def public_text(key):
    return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode('ascii')


def remove_sources(root):
    for relative in PROTECTED_MODULES:
        source = root / relative
        for suffix in ('.py', '.pyc', '.pyo', '.c', '.cpp', '.bak', '.old'):
            source.with_suffix(suffix).unlink(missing_ok=True)
        cache = source.parent / '__pycache__'
        if cache.is_dir():
            for path in cache.glob(source.stem + '.*'):
                path.unlink()


def protect_tree(root, key, version, build, license_public_key=None):
    """Only mutate a disposable staging tree, with no Git metadata."""
    compiler = shutil.which('cythonize')
    if not compiler:
        raise RuntimeError('Cython compiler is unavailable; install requirements-release.txt in the release environment')
    root = Path(root).resolve()
    if (root / '.git').exists() or root == ROOT:
        raise ValueError('Refusing to compile a development checkout')
    if not (root / 'LICENSES/Cython-APACHE-2.0.txt').is_file():
        raise ValueError('Cython Apache license notice is required in the release')
    if not root.is_dir() or not all((root / path).is_file() for path in PROTECTED_MODULES):
        raise ValueError('Release staging lacks required protected source')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,99}', version) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,99}', build):
        raise ValueError('Invalid release VERSION or BUILD')
    if not license_public_key or len(base64.b64decode(license_public_key, validate=True)) != 32:
        raise ValueError('An official Ed25519 license public key is required')
    # Pin verification only in the disposable source that will be compiled.
    guard = root / 'apps/system/release_guard.py'
    text = guard.read_text(encoding='utf-8')
    if "PUBLIC_KEY = ''" not in text:
        raise ValueError('Release guard is not the expected development source')
    guard.write_text(text.replace("PUBLIC_KEY = ''", 'PUBLIC_KEY = ' + repr(public_text(key))).replace("LICENSE_KEY = ''", 'LICENSE_KEY = ' + repr(license_public_key)), encoding='utf-8')
    for name, value in (('VERSION', version), ('BUILD', build)):
        (root / name).write_text(value + '\n', encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='dtcall-cython-') as folder:
        # Generated C and object files contain source strings: keep them outside the delivery tree.
        driver = Path(folder) / 'compile.py'
        driver.write_text(
            'from setuptools import setup, Extension\nfrom Cython.Build import cythonize\nimport sys, pathlib\n'
            'root=pathlib.Path(sys.argv.pop(1))\npaths=' + repr(PROTECTED_MODULES) + '\n'
            'extensions=[Extension(p[:-3].replace("/","."), [str(root/p)]) for p in paths]\n'
            'setup(ext_modules=cythonize(extensions, build_dir=' + repr(str(Path(folder) / 'c')) + ', '
            'compiler_directives={"language_level":3,"binding":True,"annotation_typing":False,"embedsignature":False,"emit_code_comments":False}))\n', encoding='utf-8')
        subprocess.run([sys.executable, str(driver), str(root), 'build_ext', '--build-lib', str(root), '--build-temp', str(Path(folder) / 'objects')], cwd=folder, check=True)
    artifacts = {}
    for source in PROTECTED_MODULES:
        path = root / source
        matches = [path.with_name(path.stem + suffix) for suffix in importlib.machinery.EXTENSION_SUFFIXES]
        matches = [candidate for candidate in matches if candidate.is_file()]
        if len(matches) != 1:
            raise ValueError('Missing or ambiguous compiled extension: ' + source)
        artifacts[source] = matches[0].relative_to(root).as_posix()
    remove_sources(root)
    manifest = seal_tree(root, key, version, build, artifacts)
    # Load the compiled verifier in a fresh process; compiled vs source import resolution is part of the check.
    subprocess.run([sys.executable, '-B', '-c',
                    'import importlib.machinery; from pathlib import Path; from apps.system import release_guard as g; '
                    'assert g.PUBLIC_KEY; assert any(g.__file__.endswith(s) for s in importlib.machinery.EXTENSION_SUFFIXES); '
                    'g.verify_runtime(Path.cwd())'], cwd=root, check=True)
    # Django discovers native commands through pkgutil; exercise actual startup and imports.
    environment = dict(os.environ, DJANGO_SETTINGS_MODULE='dtcall.settings',
                       DJANGO_SECRET_KEY='release-build-self-check', DATABASE_ENGINE='sqlite',
                       DATABASE_NAME=':memory:', CSRF_TRUSTED_ORIGINS='http://localhost',
                       TELEMETRY_DISABLED='true')
    subprocess.run([sys.executable, '-B', '-c',
                    'import django, importlib; django.setup(); from django.core.management import get_commands; '
                    'from apps.system import release_guard as g; '
                    '[importlib.import_module(p[:-3].replace("/", ".")) for p in g.PROTECTED_MODULES]; '
                    'assert all(c in get_commands() for c in ("telemetry", "run_acquisition_worker"))'],
                   cwd=root, env=environment, check=True)
    return manifest


def seal_tree(root, key, version, build, artifacts):
    """Sign the whole immutable tree after package generation; mutable runtime data is excluded."""
    root = Path(root).resolve()
    files = {}
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError('Release symlinks are forbidden')
        if (not path.is_file() or relative in {MANIFEST, SIGNATURE, 'checksums.sha256'} or '__pycache__' in path.parts
                or relative.startswith(MUTABLE_PREFIXES)):
            continue
        files[relative] = sha256(path)
    manifest = dict(schema=1, method='cython', version=version, build=build, python=sys.implementation.cache_tag,
                    platform=sys.platform, machine=platform.machine(), protected=artifacts, files=files)
    (root / MANIFEST).write_bytes(canonical(manifest) + b'\n')
    (root / SIGNATURE).write_bytes(base64.b64encode(key.sign(DOMAIN + canonical(manifest))) + b'\n')
    verify_tree(root, public_text(key))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--key-file', type=Path, required=True)
    parser.add_argument('--license-public-key-file', type=Path, required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--build', required=True)
    args = parser.parse_args()
    if sys.platform != 'linux' or platform.machine().lower() != 'x86_64' or sys.version_info[:2] != (3, 11):
        parser.error('Official releases require CPython 3.11 on Linux x86_64')
    protect_tree(args.root, load_private_key(args.key_file), args.version, args.build, args.license_public_key_file.read_text(encoding='ascii').strip())


if __name__ == '__main__':
    main()
