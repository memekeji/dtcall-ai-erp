"""Disposable CI smoke: compile real application, optionally build and inspect its image."""
import base64
import json
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from apps.system.release_guard import PROTECTED_MODULES
from scripts.release_protection import protect_tree
from scripts.build_release_zip import copy_project

if sys.platform != 'linux' or platform.machine().lower() != 'x86_64' or sys.version_info[:2] != (3, 11):
    raise SystemExit('Native release validation requires Linux x86_64 CPython 3.11')

with tempfile.TemporaryDirectory(prefix='dtcall-native-protection-') as temporary:
    stage = Path(temporary) / 'stage'
    stage.mkdir()
    copy_project(stage)
    key = Ed25519PrivateKey.generate()
    license_key = base64.b64encode(Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode('ascii')
    manifest = protect_tree(stage, key, 'ci-native', 'ci-native', license_key)
    assert manifest['method'] == 'cython'
    assert len(manifest['protected']) == len(PROTECTED_MODULES)
    assert all(not (stage / module).exists() for module in PROTECTED_MODULES)
    print('All protected modules compiled, imported and verified; Django commands discovered', flush=True)
    if '--docker' in sys.argv:
        image = 'dtcall-protected-ci:' + str(os.getpid())
        try:
            subprocess.run(['docker', 'build', '-f', str(root / 'Dockerfile.release'), '-t', image, str(stage)], check=True)
            subprocess.run(['docker', 'run', '--rm', '--entrypoint', 'python', image, '-B', '-c',
                            'from apps.system import release_guard as g; '
                            'assert g.LICENSE_KEY == ' + repr(license_key) + '; '
                            'g.verify_runtime("/app"); '
                            'assert all(not __import__("pathlib").Path("/app", p).exists() for p in g.PROTECTED_MODULES)'], check=True)
            saved = Path(temporary) / 'image.tar'
            subprocess.run(['docker', 'image', 'save', '-o', str(saved), image], check=True)
            forbidden = {'app/' + p[:-3] + suffix for p in PROTECTED_MODULES
                         for suffix in ('.py', '.pyc', '.pyo', '.c', '.cpp', '.bak', '.old')}
            layers = 0
            with tarfile.open(saved) as archive:
                metadata = json.load(archive.extractfile('manifest.json'))
                for name in {layer for item in metadata for layer in item['Layers']}:
                    layers += 1
                    with tarfile.open(fileobj=archive.extractfile(name), mode='r|*') as layer:
                        for member in layer:
                            path = member.name.removeprefix('./').lstrip('/')
                            assert path not in forbidden, 'Protected source leaked into image layer: ' + path
                            assert not any(path.startswith('app/' + p + '.') for p in PROTECTED_MODULES), path
            assert layers
            print('Protected Docker runtime and every saved image layer verified', flush=True)
        finally:
            subprocess.run(['docker', 'image', 'rm', '-f', image], check=False)
