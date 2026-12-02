import unittest
import hashlib
import json
import tempfile
from unittest.mock import patch
from pathlib import Path

from scripts.build_release_zip import copy_voice_models, is_python_release_file, shell_scripts


class PythonReleaseFileSelectionTests(unittest.TestCase):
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
            'docs/plans/2026-11-27-official-update-log-design.md',
            '.merge-backup/legacy.txt',
        )

        for path in excluded_paths:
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

    def test_generated_install_and_update_scripts_use_privileged_agent(self):
        scripts = shell_scripts()

        for name in ('install.sh', 'update.sh'):
            with self.subTest(script=name):
                self.assertIn('bootstrap_update_agent.sh', scripts[name])
                self.assertNotIn('import_release_package', scripts[name])

    def test_generated_baota_update_script_repairs_department_schema_before_reload(self):
        scripts = shell_scripts()

        script = scripts['baota_update.sh'].replace('"${manage[@]}"', 'manage.py')
        self.assertLess(script.index('-m pip install'), script.index('rsync -a "${ownership[@]}"'))
        self.assertIn('ffmpeg', script)
        self.assertIn('runtime/voice/', script)

        self.assertIn('manage.py repair_department_schema', script)
        self.assertIn(
            'manage.py repair_department_schema --record-migration', script
        )
        self.assertIn('manage.py repair_department_schema --check', script)
        self.assertIn('manage.py migrate contract --noinput', script)
        self.assertIn('manage.py migrate customer --noinput', script)
        self.assertIn(
            'manage.py repair_finance_expense_schema --record-migration', script
        )
        self.assertIn('manage.py migrate finance --noinput', script)
        self.assertIn('manage.py repair_finance_expense_schema --check', script)
        self.assertNotIn('manage.py migrate_idempotent --noinput', script)
        self.assertIn('manage.py collectstatic --noinput', script)
        self.assertIn('manage.py migrate --noinput', script)
        self.assertLess(script.index('manage.py migrate --noinput'), script.index('manage.py collectstatic --noinput'))
        self.assertIn('manage.py check --deploy', script)
        self.assertLess(
            script.index('manage.py migrate contract --noinput'),
            script.index('manage.py migrate customer --noinput'),
        )
        self.assertLess(
            script.index('manage.py migrate customer --noinput'),
            script.index('manage.py repair_finance_expense_schema --record-migration'),
        )
        self.assertLess(
            script.index('manage.py repair_finance_expense_schema --record-migration'),
            script.index('manage.py migrate finance --noinput'),
        )
        self.assertLess(
            script.index('manage.py migrate finance --noinput'),
            script.index('manage.py repair_department_schema'),
        )
        self.assertIn('0010_customerorder_order_type_and_supplier', script)
        self.assertIn('0011_customer_name_unique', script)
        self.assertIn('0012_customerorder_expiry_date_and_more', script)
        self.assertIn('0007_expense_approval', script)
        self.assertIn('0011_accountspayable_purchase_contract_id', script)
        self.assertIn('manage.py check --deploy', script)
        self.assertNotIn('pgrep', script)
        self.assertNotIn('kill -HUP', script)
        self.assertNotIn('docker compose', script)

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

        self.assertIn("write_text(stage / 'BUILD', args.build.strip() + '\\n')", source)

    def test_bootstrap_agent_verifies_running_release_identity_and_migration(self):
        source = Path(__file__).with_name('bootstrap_update_agent.sh').read_text(
            encoding='utf-8'
        )

        self.assertIn('release package is missing BUILD', source)
        self.assertIn('verify_running_release', source)
        self.assertIn('/app/VERSION', source)
        self.assertIn('/app/BUILD', source)
        self.assertIn('0004_normalize_admin_legacy_timestamps', source)


if __name__ == '__main__':
    unittest.main()
