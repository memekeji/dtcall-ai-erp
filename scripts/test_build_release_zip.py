import unittest
import base64
import hashlib
import json
import tempfile
from unittest.mock import patch
from pathlib import Path

from scripts.build_release_zip import bundle_license_public_key, compose_content, copy_voice_models, is_python_release_file, shell_scripts


class PythonReleaseFileSelectionTests(unittest.TestCase):
    def test_bundles_only_canonical_public_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'public.txt'
            stage = root / 'stage'
            source.write_bytes(base64.b64encode(b'a' * 64))
            with self.assertRaises(ValueError):
                bundle_license_public_key(source, stage)
            self.assertFalse((stage / 'LICENSE_PUBLIC_KEY').exists())
            public_key = base64.b64encode(b'a' * 32)
            source.write_bytes(public_key)
            bundle_license_public_key(source, stage)
            self.assertEqual((stage / 'LICENSE_PUBLIC_KEY').read_bytes(), public_key + b'\n')

    def test_release_copies_only_verified_voice_model_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            voice = root / 'runtime' / 'voice'
            voice.mkdir(parents=True)
            (voice / 'model.onnx').write_bytes(b'neural-model')
            (voice / 'private-recording.wav').write_bytes(b'not-for-release')
            (voice / 'models.json').write_text(json.dumps({'files': {
                'model.onnx': hashlib.sha256(b'neural-model').hexdigest(),
            }}))
            with patch('scripts.build_release_zip.ROOT', root):
                destination = root / 'release'
                copy_voice_models(destination)
                self.assertEqual((destination / 'runtime/voice/model.onnx').read_bytes(), b'neural-model')
                self.assertFalse((destination / 'runtime/voice/private-recording.wav').exists())
                (voice / 'model.onnx').write_bytes(b'tampered')
                with self.assertRaises(ValueError):
                    copy_voice_models(destination)

    def test_excludes_independent_non_python_projects_and_recovery_artifacts(self):
        excluded_paths = (
            'go-react-mysql-rewrite/backend/main.go',
            '_recovery_go_react_rewrite/frontend/package.json',
            '官网-独立项目/package.json',
            'dist/releases/release-notes-20261209.1.md',
            'docs/plans/2026-11-27-official-update-log-design.md',
            '.merge-backup/legacy.txt',
        )

        for path in excluded_paths:
            with self.subTest(path=path):
                self.assertFalse(is_python_release_file(path))

    def test_excludes_build_policy_and_test_helpers_from_customer_package(self):
        for path in ('AGENTS.md', 'RELEASE_PROTECTION.md', '.github/workflows/ci.yml',
                     'requirements-release.txt', 'scripts/test_release_native_build.py',
                     'scripts/release_protection.py', 'scripts/verify_release_package.py',
                     'apps/system/tests_commercial_license.py'):
            with self.subTest(path=path):
                self.assertFalse(is_python_release_file(path))

    def test_keeps_django_source_assets_and_deployment_files(self):
        included_paths = (
            'apps/customer/views.py',
            'dtcall/settings.py',
            'templates/customer/customer_list.html',
            'static/js/app.js',
            'docker-compose.yml',
            'requirements.txt',
        )

        for path in included_paths:
            with self.subTest(path=path):
                self.assertTrue(is_python_release_file(path))

    def test_release_compose_runs_database_migration_before_web(self):
        compose = compose_content(Path(__file__).parents[1] / 'docker-compose.yml')

        self.assertIn("command: ['python', 'manage.py', 'prepare_database', '--startup']", compose)
        self.assertIn('migration:\n    condition: service_completed_successfully', compose)
        self.assertLess(compose.index('  migration:'), compose.index('  web:'))

    def test_generated_install_and_update_scripts_use_privileged_agent(self):
        scripts = shell_scripts()

        for name in ('install.sh', 'update.sh'):
            with self.subTest(script=name):
                self.assertIn('bootstrap_update_agent.sh', scripts[name])
                self.assertNotIn('import_release_package', scripts[name])

    def test_generated_baota_update_script_uses_guarded_migration_before_reload(self):
        scripts = shell_scripts()

        script = scripts['baota_update.sh'].replace('"${manage[@]}"', 'manage.py')
        self.assertLess(script.index('-m pip install'), script.index('rsync -a "${ownership[@]}"'))
        self.assertIn('--index-url https://mirrors.aliyun.com/pypi/simple/', script)
        self.assertIn('ffmpeg', script)
        self.assertIn('runtime/voice/', script)

        self.assertNotIn('manage.py migrate', script)
        self.assertIn('manage.py collectstatic --noinput', script)
        self.assertIn('manage.py prepare_database', script)
        self.assertLess(script.index('manage.py prepare_database'), script.index('manage.py collectstatic --noinput'))
        self.assertIn('manage.py check --deploy', script)
        self.assertIn('0010_customerorder_order_type_and_supplier', script)
        self.assertIn('0011_customer_name_unique', script)
        self.assertIn('0012_customerorder_expiry_date_and_more', script)
        self.assertIn('0007_expense_approval', script)
        self.assertIn('0011_accountspayable_purchase_contract_id', script)
        self.assertIn('manage.py check --deploy', script)
        self.assertNotIn('pgrep', script)
        self.assertNotIn('kill -HUP', script)
        self.assertNotIn('docker compose', script)

    def test_generated_baota_update_script_bootstraps_pip_and_prefers_binary_wheels(self):
        script = shell_scripts()['baota_update.sh']

        # dependency install must run before source replacement
        self.assertLess(script.index('-m pip install'), script.index('rsync -a "${ownership[@]}"'))
        # bootstrap upgrade of pip/setuptools/wheel goes through the same aliyun mirror
        bootstrap = '--index-url https://mirrors.aliyun.com/pypi/simple/ --upgrade pip setuptools wheel'
        self.assertIn(bootstrap, script)
        self.assertLess(script.index(bootstrap), script.index('--prefer-binary'))
        # wheel-only installs avoid sdist builds on hosts without a compiler toolchain
        self.assertIn('--prefer-binary', script)
        # a failing install is retried once and its pip log path is surfaced to the operator
        self.assertEqual(script.count('--prefer-binary'), 2)
        self.assertIn('pip_log=', script)
        self.assertIn('see $pip_log', script)

    def test_release_zip_requirements_come_from_the_repository_pin_file(self):
        """The online update package must carry repo requirements.txt, never build-time pins."""
        from scripts.build_release_zip import EXCLUDED_RELEASE_FILES

        root = Path(__file__).parents[1]
        requirements = root / 'requirements.txt'
        self.assertTrue(requirements.is_file())
        self.assertNotIn('requirements.txt', {Path(item).name for item in EXCLUDED_RELEASE_FILES})
        self.assertIn('requirements-release.txt', EXCLUDED_RELEASE_FILES)
        self.assertTrue(is_python_release_file('requirements.txt'))
        self.assertFalse(is_python_release_file('requirements-release.txt'))
        # every runtime pin must be an exact version so pip cannot resolve drifting releases
        for line in requirements.read_text(encoding='utf-8').splitlines():
            entry = line.split('#', 1)[0].strip()
            if entry:
                self.assertIn('==', entry, f'非精确 pin：{entry}')
        # the build toolchain file only carries packaging-time pins
        release_pins = [
            line.split('#', 1)[0].strip()
            for line in (root / 'requirements-release.txt').read_text(encoding='utf-8').splitlines()
        ]
        self.assertTrue(release_pins)
        self.assertTrue(all(name.rpartition('==')[0].lower() in {'cython', 'setuptools', 'pip', 'wheel'}
                            for name in release_pins))

    def test_generated_baota_update_script_targets_the_current_dtcall_project(self):
        script = shell_scripts()['baota_update.sh']

        self.assertIn(
            'project_root="${DTCALL_BAOTA_PROJECT_ROOT:-/www/wwwroot/dtcall}"',
            script,
        )
        self.assertNotIn(
            'project_root="${DTCALL_BAOTA_PROJECT_ROOT:-/www/wwwroot/erp51mimu}"',
            script,
        )

    def test_generated_baota_update_script_uses_python_zip_extraction(self):
        script = shell_scripts()['baota_update.sh']

        self.assertIn('zipfile.ZipFile', script)
        self.assertIn('DTCALL_TRUSTED_VERIFIER_ROOT', script)
        self.assertLess(script.index('Candidate cannot verify itself'), script.index('from apps.system.release_guard import verify_candidate'))
        self.assertIn('verify_candidate(destination)', script)
        self.assertIn('remove_legacy_sources(sys.argv[2])', script)
        self.assertNotIn('sha256sum -c checksums.sha256', script)
        self.assertNotIn('unzip -q "$package"', script)

    def test_generated_baota_update_script_does_not_source_dotenv_file(self):
        script = shell_scripts()['baota_update.sh']

        self.assertIn('Django loads .env using its own KEY=VALUE parser', script)
        self.assertNotIn('source "$env_file"', script)
        self.assertNotIn('source "$normalized_env_file"', script)
        self.assertNotIn("tr -d '\\r' < \"$env_file\"", script)

    def test_generated_baota_update_script_stops_before_replacing_files_on_backup_failure(self):
        script = shell_scripts()['baota_update.sh']

        self.assertIn('fail "Database backup failed; no application files were replaced', script)
        self.assertIn('if backup_result=', script)
        self.assertNotIn('|| fail "database backup failed: $backup_result"', script)

    def test_release_builder_includes_baota_update_script(self):
        source = Path(__file__).with_name('build_release_zip.py').read_text(
            encoding='utf-8'
        )

        self.assertIn("'baota_update.sh'", source)

    def test_release_builder_includes_a_build_identity_file(self):
        source = Path(__file__).with_name('build_release_zip.py').read_text(
            encoding='utf-8'
        )

        self.assertIn("build = args.build.strip()", source)
        self.assertIn("write_text(stage / 'BUILD', build + '\\n')", source)

    def test_bootstrap_agent_verifies_running_release_identity_and_migration(self):
        source = Path(__file__).with_name('bootstrap_update_agent.sh').read_text(
            encoding='utf-8'
        )

        self.assertIn('release package is missing BUILD', source)
        self.assertIn('verify_running_release', source)
        self.assertIn('/app/VERSION', source)
        self.assertIn('/app/BUILD', source)
        self.assertIn('python manage.py prepare_database --check', source)


if __name__ == '__main__':
    unittest.main()
