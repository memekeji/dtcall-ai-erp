from unittest.mock import patch
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse


class OfflineUpdateImportAPITests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='update-admin',
            password='secure-password-123',
            email='update-admin@example.com',
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)

    def test_main_page_issues_csrf_token_for_offline_package_upload(self):
        template = Path(__file__).resolve().parents[2] / 'templates' / 'home' / 'base.html'

        self.assertIn('name="csrf-token" content="{{ csrf_token }}"', template.read_text(encoding='utf-8'))

    @patch('apps.system.update_agent.dispatch_update_action')
    @patch('apps.system.version_service.save_uploaded_package')
    def test_import_package_accepts_authenticated_upload_with_csrf_token(
        self, save_uploaded_package, dispatch_update_action
    ):
        csrf_token = 'a' * 64
        self.client.cookies['csrftoken'] = csrf_token
        save_uploaded_package.return_value = {'file': '/app/runtime/updater/uploads/dtcall-release.zip'}
        dispatch_update_action.return_value = {'success': True, 'message': '导入成功'}

        response = self.client.post(
            reverse('system:update_import_package_api'),
            {'package': SimpleUploadedFile('dtcall-release.zip', b'package-content', content_type='application/zip')},
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertTrue(response.json()['success'])
        self.assertEqual(response.json()['uploaded_from'], 'dtcall-release.zip')
        save_uploaded_package.assert_called_once()
        dispatch_update_action.assert_called_once_with(
            'offline-import',
            {'zip_path': '/app/runtime/updater/uploads/dtcall-release.zip'},
        )

    @patch('apps.system.version_service.perform_offline_import')
    @patch('apps.system.update_agent.dispatch_update_action')
    @patch('apps.system.version_service.save_uploaded_package')
    def test_import_package_never_falls_back_to_web_container(
        self, save_uploaded_package, dispatch_update_action, perform_offline_import
    ):
        csrf_token = 'b' * 64
        self.client.cookies['csrftoken'] = csrf_token
        save_uploaded_package.return_value = {'file': '/app/runtime/updater/uploads/dtcall-release.zip'}
        dispatch_update_action.return_value = {
            'success': False,
            'error': '更新代理未启用，Web 服务无权直接更新 /opt/dtcall。',
            'error_code': 'update_agent_unavailable',
        }

        response = self.client.post(
            reverse('system:update_import_package_api'),
            {'package': SimpleUploadedFile('dtcall-release.zip', b'package-content', content_type='application/zip')},
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['error_code'], 'update_agent_unavailable')
        dispatch_update_action.assert_called_once()
        perform_offline_import.assert_not_called()
