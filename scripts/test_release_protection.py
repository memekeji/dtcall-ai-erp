import base64
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from apps.system import release_guard as guard


class ReleaseProtectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.key = Ed25519PrivateKey.generate()
        self.public = base64.b64encode(self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        self.protected = {}
        for source in guard.PROTECTED_MODULES:
            artifact = source[:-3] + '.test.so'
            path = self.root / artifact
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'fixture extension')
            self.protected[source] = artifact
        for name, value in (('VERSION', '20261210.1'), ('BUILD', 'fixture')):
            (self.root / name).write_text(value)
        self.manifest = dict(schema=1, method='cython', version='20261210.1', build='fixture', python='fixture', platform='fixture', machine='fixture',
                             protected=self.protected, files={name: guard.sha256(self.root / name) for name in (*self.protected.values(), 'VERSION', 'BUILD')})
        self.sign()

    def sign(self):
        (self.root / guard.MANIFEST).write_bytes(guard.canonical(self.manifest))
        (self.root / guard.SIGNATURE).write_bytes(base64.b64encode(self.key.sign(guard.DOMAIN + guard.canonical(self.manifest))))

    def verify(self):
        return guard.verify_tree(self.root, self.public, check_platform=False)

    def test_valid_signature_and_tampered_file(self):
        self.assertEqual(self.verify()['build'], 'fixture')
        (self.root / next(iter(self.protected.values()))).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'integrity'):
            self.verify()

    def test_unsigned_extra_source_and_bad_types_are_rejected(self):
        (self.root / 'private-backup.py').write_text('backup')
        with self.assertRaisesRegex(ValueError, 'Unsealed'):
            self.verify()
        (self.root / 'private-backup.py').unlink()
        self.manifest['machine'] = []
        self.sign()
        with self.assertRaisesRegex(ValueError, 'identity types'):
            self.verify()

    def test_runtime_log_files_do_not_invalidate_release(self):
        log = self.root / 'logs/django.log'
        log.parent.mkdir()
        log.write_text('startup self-check output')
        self.assertEqual(self.verify()['build'], 'fixture')

    def test_unsigned_bytecode_or_mutable_payload_is_rejected_in_candidate(self):
        for relative in ('apps/__pycache__/unknown.cpython-311.pyc', 'media/unsigned.py'):
            with self.subTest(path=relative):
                extra = self.root / relative
                extra.parent.mkdir(parents=True, exist_ok=True)
                extra.write_bytes(b'unsigned')
                with self.assertRaisesRegex(ValueError, 'Unsealed'):
                    self.verify()
                extra.unlink()

    def test_complete_zip_and_voice_integrity_before_release(self):
        from scripts.verify_release_package import verify_package

        voice = self.root / 'runtime/voice'
        voice.mkdir(parents=True)
        (voice / 'model.bin').write_bytes(b'fixture voice model')
        (voice / 'models.json').write_text(json.dumps({'files': {
            'model.bin': guard.sha256(voice / 'model.bin')}}))
        (self.root / 'manifest.json').write_text(json.dumps({'version': '20261210.1', 'build': 'fixture'}))
        (self.root / 'release-notes.md').write_text('Fixture release notes')
        (self.root / 'compose').mkdir()
        (self.root / 'compose/docker-compose.yml').write_text('services: {}')
        self.manifest.update(python='cpython-311', platform='linux', machine='x86_64')
        self.manifest['files'] = {p.relative_to(self.root).as_posix(): guard.sha256(p)
                                  for p in self.root.rglob('*') if p.is_file()
                                  and p.name not in {guard.MANIFEST, guard.SIGNATURE}}
        self.sign()
        checksums = '\n'.join(f'{guard.sha256(p)}  {p.relative_to(self.root).as_posix()}'
                              for p in self.root.rglob('*') if p.is_file())
        (self.root / 'checksums.sha256').write_text(checksums + '\n')
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder) / 'fixture.zip'
            with zipfile.ZipFile(package, 'w') as archive:
                for path in self.root.rglob('*'):
                    if path.is_file():
                        archive.write(path, path.relative_to(self.root).as_posix())
            self.assertEqual(verify_package(package, self.public, '20261210.1', 'fixture')['build'], 'fixture')
            with self.assertRaisesRegex(ValueError, 'version, BUILD'):
                verify_package(package, self.public, 'different', 'fixture')
            with zipfile.ZipFile(package, 'a') as archive:
                archive.writestr('unsigned.py', 'payload')
            with self.assertRaisesRegex(ValueError, 'Unsealed'):
                verify_package(package, self.public, '20261210.1', 'fixture')

    def test_wrong_key_forgery_is_rejected(self):
        self.key = Ed25519PrivateKey.generate()
        self.sign()
        with self.assertRaisesRegex(ValueError, 'signature'):
            self.verify()

    def test_plaintext_bytecode_and_missing_binary_are_rejected(self):
        source = self.root / guard.PROTECTED_MODULES[0]
        source.write_text('plaintext')
        with self.assertRaisesRegex(ValueError, 'leaked'):
            self.verify()
        source.unlink()
        cache = source.parent / '__pycache__'
        cache.mkdir()
        (cache / (source.stem + '.cpython-311.pyc')).write_bytes(b'bytecode')
        with self.assertRaisesRegex(ValueError, 'bytecode'):
            self.verify()

    def test_identity_coverage_and_path_traversal(self):
        (self.root / 'BUILD').write_text('wrong')
        with self.assertRaisesRegex(ValueError, 'identity'):
            self.verify()
        (self.root / 'BUILD').write_text('fixture')
        self.manifest['protected'].pop(guard.PROTECTED_MODULES[-1])
        self.sign()
        with self.assertRaisesRegex(ValueError, 'coverage'):
            self.verify()
        with self.assertRaises(ValueError):
            guard.safe_file(self.root, '../outside')

    def test_development_is_plaintext_but_cannot_load_release_metadata(self):
        with patch.object(guard, 'PUBLIC_KEY', ''):
            with self.assertRaisesRegex(ValueError, 'development'):
                guard.verify_runtime(self.root)
            (self.root / guard.MANIFEST).unlink()
            (self.root / guard.SIGNATURE).unlink()
            self.assertIsNone(guard.verify_runtime(self.root))

    def test_missing_compiler_fails_without_deleting_sources(self):
        from scripts.release_protection import protect_tree
        source = self.root / guard.PROTECTED_MODULES[0]
        source.write_text('untouched')
        with patch('scripts.release_protection.shutil.which', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'compiler'):
                protect_tree(self.root, self.key, 'v', 'b')
        self.assertEqual(source.read_text(), 'untouched')


if __name__ == '__main__':
    unittest.main()
