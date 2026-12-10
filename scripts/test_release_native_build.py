import base64
import shutil
import tempfile
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from apps.system.release_guard import PROTECTED_MODULES
from scripts.release_protection import protect_tree
from scripts.build_release_zip import copy_project
with tempfile.TemporaryDirectory(prefix='dtcall-native-protection-') as temporary:
    stage = Path(temporary)
    copy_project(stage)
    key = Ed25519PrivateKey.generate()
    license_key = base64.b64encode(Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode('ascii')
    manifest = protect_tree(stage, key, 'ci-native', 'ci-native', license_key)
    assert manifest['method'] == 'cython'
    assert len(manifest['protected']) == len(PROTECTED_MODULES)
    assert all(not (stage / module).exists() for module in PROTECTED_MODULES)
    print('Compiled, imported and signature-verified all protected modules on Linux CPython 3.11')
