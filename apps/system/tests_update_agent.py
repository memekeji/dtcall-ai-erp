import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import resolve, reverse


class UpdateAccessTests(SimpleTestCase):
    def call_endpoint(self, name, *permissions, method='get', anonymous=False, superuser=False, middleware=True):
        from apps.system.middleware.permission_middleware import PermissionMiddleware

        path = reverse(f'system:{name}')
        request = getattr(RequestFactory(), method)(path, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = AnonymousUser() if anonymous else Mock(
            is_authenticated=True, is_superuser=superuser, status=1, username='update-test',
            has_perm=lambda permission: permission in permissions,
        )
        view = resolve(path).func
        return PermissionMiddleware(view)(request) if middleware else view(request)

    @patch('apps.system.update_agent.uses_baota_agent', return_value=False)
    @patch('apps.system.version_service.get_rollback_info', return_value={'previous_target': '/private/old'})
    @patch('apps.system.version_service.check_for_updates', return_value={
        'latest_version': '20261201.2',
        'update_available': True,
        'update_count': 2,
        'updates': [{'version': '20261201.1', 'release_notes': '# Update notes'}],
    })
    def test_superuser_can_read_update_and_rollback_info(self, check, rollback_info, baota):
        response = self.call_endpoint('version_info_api', superuser=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'20261201.2', response.content)
        self.assertIn(b'Update notes', response.content)
        self.assertIn(b'/private/old', response.content)
        check.assert_called_once()
        rollback_info.assert_called_once()

    @patch('apps.system.version_service.check_for_updates', return_value={})
    def test_check_rejects_all_non_superusers(self, check):
        for name in ('version_info_api', 'baota_update_status_api'):
            self.assertEqual(self.call_endpoint(name, anonymous=True).status_code, 401)
            for permissions in ((), ('user.view_config',), ('user.change_config',)):
                with self.subTest(name=name, permissions=permissions):
                    self.assertEqual(self.call_endpoint(name, *permissions, middleware=False).status_code, 403)
        check.assert_not_called()

    @patch('apps.system.update_agent.dispatch_update_action', return_value={'success': True})
    @patch('apps.system.update_agent.uses_baota_agent', return_value=False)
    def test_update_actions_require_superuser(self, baota, dispatch):
        for name in ('update_backup_api', 'update_execute_api', 'update_import_package_api', 'update_rollback_api'):
            with self.subTest(name=name):
                self.assertEqual(
                    self.call_endpoint(name, 'user.change_config', method='post', middleware=False).status_code, 403,
                )
        dispatch.assert_not_called()
        self.assertEqual(self.call_endpoint('update_backup_api', method='post', superuser=True).status_code, 200)
        dispatch.assert_called_once_with('backup')

    def test_renewal_endpoints_reject_non_superuser(self):
        self.assertEqual(self.call_endpoint('deployment_renewal_plans', 'user.change_config').status_code, 403)
        self.assertEqual(self.call_endpoint('deployment_create_order', 'user.change_config', method='post').status_code, 403)

    def test_sidebar_and_renewal_markup_are_superuser_only(self):
        from apps.system.context_processors import system_version

        for superuser in (False, True):
            with self.subTest(superuser=superuser):
                request = RequestFactory().get('/home/main/')
                request.user = Mock(is_authenticated=True, is_superuser=superuser, has_perm=Mock(return_value=True))
                html = render_to_string('home/base.html', {'request': request, **system_version(request)})
                for marker in ('id="sidebarVersionFooter"', static('js/update.js'), 'id="changelogOverlay"',
                               'id="deployment-renewal-dialog"', 'id="deployment-renewal-open"'):
                    self.assertEqual(marker in html, superuser, marker)
                self.assertIn('id="deployment-message"', html)
                if not superuser:
                    self.assertNotIn('id="deployment-payment-progress"', html)


class UpdateReleaseHistoryTests(SimpleTestCase):
    @patch('apps.system.update_center_service.get_current_commit', return_value='current-build')
    @patch('apps.system.update_center_service.get_current_version', return_value='2026.11.04.2')
    @patch('apps.system.update_center_service.requests.get')
    @patch('apps.system.update_center_service.fetch_latest_release_info')
    def test_check_includes_all_published_intermediate_releases_in_ascending_order(
        self, fetch_latest, mock_get, get_version, get_commit
    ):
        from apps.system.update_center_service import check_for_updates

        fetch_latest.return_value = {
            'updateAvailable': True,
            'latestVersion': '20261201.1',
            'release': {'version': '20261201.1', 'releaseNotesMarkdown': '# Latest'},
            'highlights': ['latest highlight'],
        }
        mock_get.return_value.json.return_value = {
            'data': [
                {'version': '20261201.1', 'status': 'published', 'channel': 'stable', 'platform': 'linux-docker-x64', 'highlights': ['latest']},
                {'version': '20261130.5', 'status': 'published', 'channel': 'stable', 'platform': 'linux-docker-x64', 'highlights': ['30']},
                {'version': '20261128.local1', 'status': 'published', 'channel': 'stable', 'platform': 'linux-docker-x64', 'highlights': ['local']},
                {'version': '2026.11.28.5', 'status': 'published', 'channel': 'stable', 'platform': 'linux-docker-x64', 'highlights': ['28']},
                {'version': '2026.11.03.5', 'status': 'published', 'channel': 'stable', 'platform': 'linux-docker-x64'},
                {'version': '20261202.1', 'status': 'draft', 'channel': 'stable', 'platform': 'linux-docker-x64'},
                {'version': '20261201.2', 'status': 'published', 'channel': 'beta', 'platform': 'linux-docker-x64'},
            ]
        }

        result = check_for_updates()

        self.assertEqual(
            [item['version'] for item in result['updates']],
            ['2026.11.28.5', '20261128.local1', '20261130.5', '20261201.1'],
        )
        self.assertEqual(result['update_count'], 4)
        self.assertEqual(result['updates'][-1]['release_notes'], '# Latest')

    @patch('apps.system.update_center_service.get_current_commit', return_value='current-build')
    @patch('apps.system.update_center_service.get_current_version', return_value='1.0.0')
    @patch('apps.system.update_center_service.requests.get', side_effect=RuntimeError('history unavailable'))
    @patch('apps.system.update_center_service.fetch_latest_release_info')
    def test_history_failure_preserves_latest_release_and_updateability(
        self, fetch_latest, mock_get, get_version, get_commit
    ):
        from apps.system.update_center_service import check_for_updates

        fetch_latest.return_value = {
            'updateAvailable': True,
            'latestVersion': '1.1.0',
            'release': {'version': '1.1.0', 'releaseNotesMarkdown': '# Latest release'},
            'highlights': ['latest highlight'],
        }

        result = check_for_updates()

        self.assertTrue(result['update_available'])
        self.assertEqual(result['latest_version'], '1.1.0')
        self.assertEqual([item['version'] for item in result['updates']], ['1.1.0'])
        self.assertEqual(result['history_error'], 'history unavailable')


class UpdateAgentTests(SimpleTestCase):
    @patch.dict('os.environ', {'DTCALL_UPDATE_AGENT_URL': ''}, clear=False)
    def test_dispatch_fails_closed_when_agent_is_not_configured(self):
        from apps.system.update_agent import dispatch_update_action

        result = dispatch_update_action('offline-import', {'zip_path': '/app/runtime/updater/uploads/release.zip'})

        self.assertFalse(result['success'])
        self.assertEqual(result['error_code'], 'update_agent_unavailable')
        self.assertIn('docker compose up -d update-agent', result['error'])
        self.assertIn('UPDATE_BOOTSTRAP.md', result['error'])

    @override_settings(SECRET_KEY='test-update-agent-secret')
    @patch.dict('os.environ', {'DTCALL_UPDATE_AGENT_URL': 'http://update-agent:9010'}, clear=False)
    @patch('apps.system.update_agent.requests.post')
    def test_dispatches_offline_import_to_internal_agent(self, mock_post):
        from apps.system.update_agent import dispatch_update_action

        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {'success': True, 'new_version': '2026.08.11'}
        mock_post.return_value = response

        result = dispatch_update_action(
            'offline-import',
            {'zip_path': '/app/runtime/updater/uploads/dtcall-release.zip'},
        )

        self.assertTrue(result['success'])
        mock_post.assert_called_once_with(
            'http://update-agent:9010/v1/updates/offline-import',
            json={'zip_path': '/app/runtime/updater/uploads/dtcall-release.zip'},
            headers={'X-DTCall-Update-Agent-Token': 'test-update-agent-secret'},
            timeout=900,
        )

    @patch.dict('os.environ', {'DTCALL_UPDATE_AGENT_URL': 'http://update-agent:9010'}, clear=False)
    @patch('apps.system.update_agent.requests.post')
    def test_dispatch_preserves_agent_business_error(self, mock_post):
        from apps.system.update_agent import dispatch_update_action

        response = Mock()
        response.json.return_value = {'success': False, 'error': '更新包校验失败'}
        mock_post.return_value = response

        result = dispatch_update_action('offline-import', {'zip_path': '/app/runtime/updater/uploads/release.zip'})

        self.assertEqual(result, {'success': False, 'error': '更新包校验失败'})

    @patch('apps.system.update_agent.perform_offline_import')
    def test_agent_executes_offline_import_locally(self, mock_import):
        from apps.system.update_agent import execute_update_action

        mock_import.return_value = {'success': True, 'new_version': '2026.08.11'}
        result = execute_update_action(
            'offline-import',
            {'zip_path': '/app/runtime/updater/uploads/dtcall-release.zip'},
        )

        self.assertEqual(result, {'success': True, 'new_version': '2026.08.11'})
        mock_import.assert_called_once_with('/app/runtime/updater/uploads/dtcall-release.zip')


class PreUpdateDatabaseBackupTests(SimpleTestCase):
    @override_settings(
        DATABASES={
            'default': {
                'ENGINE': 'django.db.backends.mysql',
                'NAME': 'erp51mimu',
                'USER': 'erp51mimu',
                'PASSWORD': 'test-password',
                'HOST': '127.0.0.1',
                'PORT': '3306',
            }
        }
    )
    @patch('apps.system.update_center_service.subprocess.run')
    @patch('apps.system.update_center_service.BASE_DIR')
    def test_backup_database_uses_mysqldump_for_mysql_engine(self, mock_base_dir, mock_run):
        from apps.system.update_center_service import backup_database

        with tempfile.TemporaryDirectory() as temporary:
            mock_base_dir.__truediv__.side_effect = Path(temporary).__truediv__

            def write_dump(command, **_kwargs):
                output = next(item.split('=', 1)[1] for item in command if item.startswith('--result-file='))
                Path(output).write_bytes(b'-- MySQL dump\n')
                return Mock(returncode=0, stderr='')

            mock_run.side_effect = write_dump

            result = backup_database()

        self.assertTrue(result['success'])
        command = mock_run.call_args.args[0]
        self.assertEqual(command[0], 'mysqldump')
        self.assertIn('--single-transaction', command)
        self.assertIn('--host=127.0.0.1', command)
        self.assertIn('--port=3306', command)
        self.assertEqual(command[-1], 'erp51mimu')
        self.assertEqual(mock_run.call_args.kwargs['env']['MYSQL_PWD'], 'test-password')


class UpdateComposeCommandTests(SimpleTestCase):
    @patch.dict('os.environ', {'DTCALL_UPDATE_AGENT_SERVICE': 'update-agent'}, clear=False)
    @patch('apps.system.update_center_service.subprocess.run')
    @patch('apps.system.update_center_service.deploy_root')
    def test_agent_rebuilds_application_services_without_recreating_itself(self, mock_deploy_root, mock_run):
        from apps.system.update_center_service import run_compose_up

        mock_run.return_value = Mock(returncode=0, stdout='started', stderr='')
        with tempfile.TemporaryDirectory() as temporary:
            target_dir = Path(temporary)
            mock_deploy_root.return_value = target_dir
            (target_dir / '.env').write_text('DJANGO_SECRET_KEY=test-secret\n', encoding='utf-8')
            compose_dir = target_dir / 'compose'
            compose_dir.mkdir()
            (compose_dir / 'docker-compose.yml').write_text(
                'services:\n  migration:\n    build: ..\n  web:\n    build: ..\n  update-agent:\n    build: ..\n',
                encoding='utf-8',
            )

            result = run_compose_up(target_dir=target_dir)

        self.assertTrue(result['success'])
        command = mock_run.call_args.args[0]
        self.assertIn('--build', command)
        self.assertIn('--env-file', command)
        self.assertIn(str(target_dir / '.env'), command)
        self.assertIn('--project-name', command)
        self.assertIn('dtcall', command)
        self.assertIn('web', command)
        self.assertIn('migration', command)
        self.assertNotIn('update-agent', command)


class RunningReleaseVerificationTests(SimpleTestCase):
    @patch('apps.system.update_center_service.time.sleep')
    @patch('apps.system.update_center_service.subprocess.run')
    def test_verifies_web_container_build_and_all_database_migrations(
        self, mock_run, _mock_sleep
    ):
        from apps.system.update_center_service import verify_running_release

        mock_run.side_effect = [
            Mock(returncode=0, stdout='Docker Compose version v2\n', stderr=''),
            Mock(returncode=0, stdout='container-id\n', stderr=''),
            Mock(returncode=0, stdout='true\n', stderr=''),
            Mock(returncode=0, stdout='2026.08.12.8\n', stderr=''),
            Mock(returncode=0, stdout='expected-build\n', stderr=''),
            Mock(returncode=0, stdout='数据库迁移与结构版本检查通过\n', stderr=''),
        ]

        with patch(
            'apps.system.update_center_service.compose_file_for_release',
            return_value=Path(__file__),
        ):
            result = verify_running_release(
                version='2026.08.12.8',
                build='expected-build',
                timeout_seconds=1,
                interval_seconds=0,
            )

        self.assertTrue(result['success'])
        self.assertEqual(result['version'], '2026.08.12.8')
        self.assertEqual(result['build'], 'expected-build')
        self.assertTrue(result['database_schema_ready'])
        self.assertEqual(mock_run.call_args.args[0][-3:], ['manage.py', 'prepare_database', '--check'])

    @patch('apps.system.update_center_service.time.sleep')
    @patch('apps.system.update_center_service.subprocess.run')
    def test_running_release_is_rejected_when_database_migrations_are_pending(
        self, mock_run, _mock_sleep
    ):
        from apps.system.update_center_service import verify_running_release

        mock_run.side_effect = [
            Mock(returncode=0, stdout='Docker Compose version v2\n', stderr=''),
            Mock(returncode=0, stdout='container-id\n', stderr=''),
            Mock(returncode=0, stdout='true\n', stderr=''),
            Mock(returncode=0, stdout='2.0\n', stderr=''),
            Mock(returncode=0, stdout='build-2\n', stderr=''),
            Mock(returncode=1, stdout='', stderr='数据库仍有未完成迁移'),
        ]

        with patch('apps.system.update_center_service.compose_file_for_release', return_value=Path(__file__)):
            result = verify_running_release('2.0', 'build-2', timeout_seconds=1, interval_seconds=0)

        self.assertFalse(result['success'])
        self.assertIn('数据库迁移或结构版本检查未通过', result['error'])
