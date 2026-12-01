import os
import time
import json
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, Mock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.conf import settings
from django.urls import include, path
from django.urls import reverse

from apps.system.middleware.database_setup_middleware import DatabaseSetupMiddleware
from apps.system.middleware.operation_log_middleware import OperationLogMiddleware
from apps.system.middleware.permission_middleware import PermissionMiddleware
from apps.system.middleware.session_middleware import SessionMiddleware
from apps.system import database_setup
from apps.system.database_setup import build_database_config, test_database_config
from apps.system.views.database_setup_views import database_setup_view
from apps.system.views import update_health_api
from apps.system.models import (
    ServiceCategory,
    ServiceProvider,
    SystemAttachment,
    Asset,
    AssetBrand,
    AssetCategory,
    Document,
    DocumentCategory,
    DocumentReview,
    MeetingReservation,
    Notice,
    Seal,
    Vehicle,
    VehicleFee,
)
from apps.oa.models import MeetingRoom
from apps.system.forms.admin_office_forms import (
    AssetForm,
    DocumentForm,
    MeetingRoomForm,
    MeetingReservationForm,
    SealForm,
    VehicleForm,
    VehicleFeeForm,
)
from apps.system.views.admin_office_views import VehicleFeeCreateView, VehicleFeeUpdateView
from apps.system.menu_config import system_menus
from apps.system.context_processors import system_version, get_permission_from_src
from apps.system.update_center_service import (
    extract_release_package,
    perform_online_update,
    release_dir,
    run_healthcheck,
    validate_release_manifest,
)
from apps.system.views.service_config_views import ServiceConfigFormView
from apps.user.config.permission_nodes import PERMISSION_NODES, get_all_permission_codenames
from apps.user.models import Menu, SystemModule
from apps.user.models.menu import (
    MENU_CACHE_VERSION_KEY,
    MODULE_CACHE_VERSION_KEY,
    suspend_menu_cache_invalidation,
)

urlpatterns = [
    path(
        'system/config/service/',
        include(('apps.system.urls.service_config_urls', 'system'), namespace='system'),
    ),
    path('setup/database/', database_setup_view, name='database_setup'),
]

TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


class VehicleFeeViewFieldTests(SimpleTestCase):
    def test_vehicle_fee_views_only_declare_existing_model_fields(self):
        model_fields = {
            field.name
            for field in VehicleFee._meta.get_fields()
            if getattr(field, 'editable', False)
        }

        for view in (VehicleFeeCreateView, VehicleFeeUpdateView):
            with self.subTest(view=view.__name__):
                declared_fields = view.form_class._meta.fields
                self.assertTrue(set(declared_fields).issubset(model_fields))

    def test_admin_office_templates_fields_are_saved_by_forms(self):
        expected_fields = (
            (AssetForm, Asset, {'specification', 'supplier', 'warranty_period'}),
            (DocumentForm, Document, {
                'document_number', 'summary', 'security_level',
                'effective_time', 'expire_time',
            }),
            (MeetingRoomForm, MeetingRoom, {
                'has_projector', 'has_whiteboard', 'has_tv', 'has_phone',
                'has_wifi', 'equipment_list',
            }),
            (MeetingReservationForm, MeetingReservation, {'attendees'}),
            (SealForm, Seal, {'is_active'}),
            (VehicleForm, Vehicle, {
                'engine_number', 'frame_number', 'insurance_expire',
                'annual_inspection',
            }),
        )

        for form_class, model, required_fields in expected_fields:
            with self.subTest(form=form_class.__name__):
                self.assertTrue(required_fields.issubset(form_class._meta.fields))
                model_fields = {field.name for field in model._meta.get_fields()}
                self.assertTrue(set(form_class._meta.fields).issubset(model_fields))


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class AdminOfficeAjaxInteractionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='admin-office-ajax', password='test-password',
            email='admin-office@example.com',
        )
        self.client.force_login(self.user)

    def test_vehicle_fee_create_page_renders_the_model_form(self):
        response = self.client.get(
            reverse('system:admin_office:vehicle_fee_create'),
        )

        self.assertEqual(response.status_code, 200)
        for field_name in VehicleFeeForm._meta.fields:
            self.assertContains(response, f'name="{field_name}"')

    def test_meeting_room_search_and_ajax_delete_return_expected_data(self):
        target = MeetingRoom.objects.create(
            name='财务会议室', code='ROOM-FINANCE', location='财务部', capacity=12,
        )
        MeetingRoom.objects.create(
            name='研发会议室', code='ROOM-RD', location='研发部', capacity=18,
        )

        response = self.client.post(
            reverse('system:admin_office:meeting_room_list'),
            data=json.dumps({'keywords': '财务'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['id'] for item in response.json()['data']], [target.pk])

        response = self.client.post(
            reverse('system:admin_office:meeting_room_delete', args=[target.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 200)
        target.refresh_from_db()
        self.assertTrue(target.is_deleted)

    def test_asset_category_and_brand_delete_routes_are_json_apis(self):
        category = AssetCategory.objects.create(name='测试分类', code='TEST-CATEGORY')
        brand = AssetBrand.objects.create(name='测试品牌', code='TEST-BRAND')

        for name, pk, model in (
            ('asset_category_delete', category.pk, AssetCategory),
            ('asset_brand_delete', brand.pk, AssetBrand),
        ):
            with self.subTest(route=name):
                response = self.client.post(
                    reverse(f'system:admin_office:{name}', args=[pk]),
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['code'], 0)
                self.assertFalse(model.objects.filter(pk=pk).exists())

    def test_document_category_crud_page_has_working_controls(self):
        list_url = reverse('system:admin_office:document_category_list')
        response = self.client.get(list_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '功能待完善')

        create_url = reverse('system:admin_office:document_category_create')
        response = self.client.post(create_url, {
            'name': '合同文件', 'code': 'CONTRACT', 'description': '合同类公文',
        })
        self.assertRedirects(response, list_url)
        category = DocumentCategory.objects.get(code='CONTRACT')

        update_url = reverse(
            'system:admin_office:document_category_update', args=[category.pk])
        response = self.client.post(update_url, {
            'name': '合同文件', 'code': 'CONTRACT', 'description': '已更新',
        })
        self.assertRedirects(response, list_url)
        category.refresh_from_db()
        self.assertEqual(category.description, '已更新')

        delete_url = reverse(
            'system:admin_office:document_category_delete', args=[category.pk])
        response = self.client.post(
            delete_url, data=json.dumps({}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        self.assertFalse(DocumentCategory.objects.filter(pk=category.pk).exists())

    def test_ajax_delete_views_return_json_for_existing_post_clients(self):
        notice = Notice.objects.create(
            title='测试公告', content='删除交互回归', author=self.user,
        )
        seal = Seal.objects.create(name='测试印章', seal_type='company')

        response = self.client.post(
            reverse('system:admin_office:notice_delete', args=[notice.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 200)
        self.assertFalse(Notice.objects.filter(pk=notice.pk).exists())

        response = self.client.post(
            reverse('system:admin_office:seal_delete', args=[seal.pk]),
            data=json.dumps({}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.assertFalse(Seal.objects.filter(pk=seal.pk).exists())

    def test_document_approval_persists_review_and_supports_return(self):
        category = DocumentCategory.objects.create(name='通知', code='NOTICE')
        document = Document.objects.create(
            title='审批测试公文', document_number='DOC-APPROVAL-001',
            category=category, content='正文', author=self.user, status='pending',
        )
        approve_url = reverse(
            'system:admin_office:document_approve', args=[document.pk])
        response = self.client.post(
            approve_url, {'comment': '同意'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 200)
        document.refresh_from_db()
        self.assertEqual(document.status, 'approved')
        self.assertEqual(DocumentReview.objects.get(document=document).result, 'approved')

        reject_url = reverse(
            'system:admin_office:document_reject', args=[document.pk])
        response = self.client.post(
            reject_url, {'comment': '补充材料', 'result': 'returned'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 200)
        document.refresh_from_db()
        self.assertEqual(document.status, 'draft')
        self.assertEqual(DocumentReview.objects.get(document=document).result, 'returned')


class ServiceConfigFormInitialTests(TestCase):
    def test_category_query_prefills_service_form_defaults(self):
        request = RequestFactory().get(
            '/system/config/service/add/',
            {'category': ServiceCategory.STT},
        )

        view = ServiceConfigFormView()
        view.request = request

        initial = view.get_initial()

        self.assertEqual(initial['category'], ServiceCategory.STT)
        self.assertEqual(initial['provider'], ServiceProvider.ALIYUN)
        self.assertEqual(initial['name'], '语音转文本')
        self.assertTrue(initial['is_enabled'])

    @override_settings(ROOT_URLCONF=__name__)
    def test_add_service_page_renders_category_defaults(self):
        user = get_user_model().objects.create_user(
            username='system_config_tester',
            password='test-pass-123',
        )
        request = RequestFactory().get(
            '/system/config/service/add/',
            {'category': ServiceCategory.STT},
        )
        request.user = user

        response = ServiceConfigFormView.as_view()(request)
        response.render()
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('value="语音转文本"', content)
        self.assertIn('<option value="stt" selected>', content)


class AttachmentDeleteTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            username='attachment-owner', password='test-pass-123',
        )
        self.other_user = get_user_model().objects.create_user(
            username='attachment-other', password='test-pass-123',
        )

    @override_settings(MEDIA_ROOT=tempfile.gettempdir())
    def test_owner_can_delete_media_file_and_record(self):
        media_path = Path(tempfile.gettempdir()) / 'dtcall-attachment-delete-test.txt'
        media_path.write_text('attachment', encoding='utf-8')
        attachment = SystemAttachment.objects.create(
            name=media_path.name,
            original_name=media_path.name,
            file_path=str(media_path),
            file_size=10,
            file_type='text/plain',
            module='system',
            uploader=self.owner,
        )

        request = RequestFactory().post(reverse('system:attachment_delete', args=[attachment.pk]))
        request.user = self.owner
        from apps.system.views import attachment_delete
        response = attachment_delete(request, attachment.pk)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(SystemAttachment.objects.filter(pk=attachment.pk).exists())
        self.assertFalse(media_path.exists())

    def test_other_user_cannot_delete_attachment(self):
        attachment = SystemAttachment.objects.create(
            name='private.txt',
            original_name='private.txt',
            file_path='private.txt',
            file_size=10,
            file_type='text/plain',
            module='system',
            uploader=self.owner,
        )

        request = RequestFactory().post(reverse('system:attachment_delete', args=[attachment.pk]))
        request.user = self.other_user
        from apps.system.views import attachment_delete
        response = attachment_delete(request, attachment.pk)

        self.assertEqual(response.status_code, 403)
        self.assertTrue(SystemAttachment.objects.filter(pk=attachment.pk).exists())

    @override_settings(MEDIA_ROOT=tempfile.gettempdir())
    def test_delete_does_not_remove_file_outside_media_root(self):
        outside_path = Path(tempfile.gettempdir()).parent / 'dtcall-attachment-outside-test.txt'
        outside_path.write_text('attachment', encoding='utf-8')
        attachment = SystemAttachment.objects.create(
            name=outside_path.name,
            original_name=outside_path.name,
            file_path=str(outside_path),
            file_size=10,
            file_type='text/plain',
            module='system',
            uploader=self.owner,
        )

        request = RequestFactory().post(reverse('system:attachment_delete', args=[attachment.pk]))
        request.user = self.owner
        from apps.system.views import attachment_delete
        response = attachment_delete(request, attachment.pk)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(SystemAttachment.objects.filter(pk=attachment.pk).exists())
        self.assertTrue(outside_path.exists())
        outside_path.unlink()


@override_settings(ROOT_URLCONF=__name__)
class DatabaseSetupAdminInitializationTests(TestCase):
    @patch('apps.system.views.database_setup_views.has_initial_admin')
    @patch('apps.system.views.database_setup_views.get_database_state')
    def test_setup_form_only_shows_basic_database_connection_fields(
        self,
        mock_get_database_state,
        mock_has_initial_admin,
    ):
        from apps.system.database_setup import DatabaseState

        mock_get_database_state.return_value = DatabaseState(
            can_connect=False,
            has_tables=False,
            reason='未配置数据库连接',
        )
        mock_has_initial_admin.return_value = False

        response = self.client.get('/setup/database/')

        self.assertContains(response, '数据库类型')
        self.assertContains(response, '数据库名')
        self.assertContains(response, '用户名')
        self.assertNotContains(response, 'DATABASE_URL')
        self.assertNotContains(response, 'MySQL模式')
        self.assertNotContains(response, '连接复用')

    @patch('apps.system.views.database_setup_views.has_initial_admin')
    @patch('apps.system.views.database_setup_views.get_database_state')
    def test_setup_page_remains_accessible_until_admin_is_created(
        self,
        mock_get_database_state,
        mock_has_initial_admin,
    ):
        from apps.system.database_setup import DatabaseState

        mock_get_database_state.return_value = DatabaseState(
            can_connect=True,
            has_tables=True,
            reason='',
        )
        mock_has_initial_admin.return_value = False

        response = self.client.get('/setup/database/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '管理员账号')
        self.assertContains(response, 'id="setupSubmitButton"')
        self.assertContains(response, 'type="button"')

    @patch('apps.system.views.database_setup_views.run_base_migrations')
    @patch('apps.system.views.database_setup_views.apply_database_config')
    @patch('apps.system.views.database_setup_views.save_database_environment')
    @patch('apps.system.views.database_setup_views.test_database_config')
    @patch('apps.system.views.database_setup_views.build_database_config')
    @patch('apps.system.views.database_setup_views.has_initial_admin')
    @patch('apps.system.views.database_setup_views.get_database_state')
    def test_setup_page_creates_initial_admin_after_successful_database_setup(
        self,
        mock_get_database_state,
        mock_has_initial_admin,
        mock_build_database_config,
        mock_test_database_config,
        mock_save_database_environment,
        mock_apply_database_config,
        mock_run_base_migrations,
    ):
        from apps.system.database_setup import DatabaseState

        mock_get_database_state.side_effect = [
            DatabaseState(can_connect=False, has_tables=False, reason='未配置数据库连接'),
            DatabaseState(can_connect=True, has_tables=True, reason=''),
        ]
        mock_has_initial_admin.side_effect = [False, False]
        mock_build_database_config.return_value = {'ENGINE': 'django.db.backends.sqlite3', 'NAME': 'db.sqlite3'}
        migrated_state = DatabaseState(
            can_connect=True,
            has_tables=True,
            reason='',
        )

        def run_migrations_with_progress(*, progress_callback):
            progress_callback('Applying oa.0002_initial... OK')
            return migrated_state

        mock_run_base_migrations.side_effect = run_migrations_with_progress

        with patch('apps.system.views.database_setup_views.initialize_system_seed_data') as mock_seed_data:
            response = self.client.post('/setup/database/', {
                'DATABASE_ENGINE': 'sqlite',
                'DATABASE_NAME': 'db.sqlite3',
                'ADMIN_USERNAME': 'bootstrap_admin',
                'ADMIN_NAME': '初始化管理员',
                'ADMIN_EMAIL': 'bootstrap@example.com',
                'ADMIN_PASSWORD': 'InitPass123!',
                'ADMIN_PASSWORD_CONFIRM': 'InitPass123!',
            })
            stream = b''.join(response.streaming_content).decode('utf-8')

        self.assertEqual(response.status_code, 200)
        admin = get_user_model().objects.get(username='bootstrap_admin')
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_staff)
        self.assertEqual(admin.status, 1)
        self.assertEqual(admin.name, '初始化管理员')
        self.assertEqual(admin.email, 'bootstrap@example.com')
        self.assertTrue(check_password('InitPass123!', admin.pwd))
        self.assertIn('初始化完成', stream)
        self.assertIn('Applying oa.0002_initial... OK', stream)
        self.assertIn('正在初始化系统菜单与权限数据', stream)
        mock_seed_data.assert_called_once_with(force=True)
        mock_build_database_config.assert_called_once()
        mock_test_database_config.assert_called_once()
        mock_save_database_environment.assert_called_once()
        mock_apply_database_config.assert_called_once()
        mock_run_base_migrations.assert_called_once()

    @patch('apps.system.middleware.database_setup_middleware.has_initial_admin')
    @patch('apps.system.middleware.database_setup_middleware.get_database_state')
    def test_middleware_redirects_to_setup_when_admin_is_missing(
        self,
        mock_get_database_state,
        mock_has_initial_admin,
    ):
        from apps.system.database_setup import DatabaseState

        mock_get_database_state.return_value = DatabaseState(
            can_connect=True,
            has_tables=True,
            reason='',
        )
        mock_has_initial_admin.return_value = False
        middleware = DatabaseSetupMiddleware(lambda request: HttpResponse('ok'))
        request = RequestFactory().get('/user/login/')

        response = middleware(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/setup/database/')

    @patch('apps.system.middleware.database_setup_middleware.has_initial_admin')
    @patch('apps.system.middleware.database_setup_middleware.get_database_state')
    def test_middleware_uses_lightweight_database_readiness_check(
        self,
        mock_get_database_state,
        mock_has_initial_admin,
    ):
        from apps.system.database_setup import DatabaseState

        mock_get_database_state.return_value = DatabaseState(
            can_connect=True,
            has_tables=True,
        )
        mock_has_initial_admin.return_value = True
        middleware = DatabaseSetupMiddleware(lambda request: HttpResponse('ok'))

        response = middleware(RequestFactory().get('/home/main/'))

        self.assertEqual(response.status_code, 200)
        mock_get_database_state.assert_called_once_with(verify_schema=False)

    @patch('apps.system.views.database_setup_views.run_base_migrations')
    @patch('apps.system.views.database_setup_views.apply_database_config')
    @patch('apps.system.views.database_setup_views.save_database_environment')
    @patch('apps.system.views.database_setup_views.test_database_config')
    @patch('apps.system.views.database_setup_views.build_database_config')
    @patch('apps.system.views.database_setup_views.get_database_state')
    def test_setup_page_rejects_mismatched_admin_password_confirmation(
        self,
        mock_get_database_state,
        mock_build_database_config,
        mock_test_database_config,
        mock_save_database_environment,
        mock_apply_database_config,
        mock_run_base_migrations,
    ):
        from apps.system.database_setup import DatabaseState

        mock_get_database_state.return_value = DatabaseState(
            can_connect=False,
            has_tables=False,
            reason='未配置数据库连接',
        )

        with patch('apps.system.views.database_setup_views.initialize_system_seed_data') as mock_seed_data:
            response = self.client.post('/setup/database/', {
            'DATABASE_ENGINE': 'sqlite',
            'DATABASE_NAME': 'db.sqlite3',
            'ADMIN_USERNAME': 'bootstrap_admin',
            'ADMIN_NAME': '初始化管理员',
            'ADMIN_EMAIL': 'bootstrap@example.com',
            'ADMIN_PASSWORD': 'InitPass123!',
            'ADMIN_PASSWORD_CONFIRM': 'DifferentPass123!',
            })
            stream = b''.join(response.streaming_content).decode('utf-8')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username='bootstrap_admin').exists())
        self.assertIn('管理员密码与确认密码不一致', stream)
        mock_build_database_config.assert_not_called()
        mock_test_database_config.assert_not_called()
        mock_save_database_environment.assert_not_called()
        mock_apply_database_config.assert_not_called()
        mock_run_base_migrations.assert_not_called()
        mock_seed_data.assert_not_called()


class DatabaseSetupReadinessCacheTests(SimpleTestCase):
    def setUp(self):
        database_setup._clear_state_cache()

    def tearDown(self):
        database_setup._clear_state_cache()

    @patch('apps.system.database_setup._admin_queryset')
    def test_initial_admin_check_reuses_cached_result(self, mock_admin_queryset):
        mock_admin_queryset.return_value.exists.return_value = True

        self.assertTrue(database_setup.has_initial_admin())
        self.assertTrue(database_setup.has_initial_admin())

        mock_admin_queryset.return_value.exists.assert_called_once()

    @patch('apps.system.database_setup._admin_queryset')
    def test_initial_admin_check_does_not_cache_missing_admin(
        self,
        mock_admin_queryset,
    ):
        mock_admin_queryset.return_value.exists.return_value = False

        self.assertFalse(database_setup.has_initial_admin())
        self.assertFalse(database_setup.has_initial_admin())

        self.assertEqual(mock_admin_queryset.return_value.exists.call_count, 2)

    @patch('apps.system.database_setup._admin_queryset')
    def test_clearing_database_state_also_invalidates_initial_admin_check(
        self,
        mock_admin_queryset,
    ):
        mock_admin_queryset.return_value.exists.return_value = True

        self.assertTrue(database_setup.has_initial_admin())
        self.assertTrue(database_setup.has_initial_admin())
        database_setup._clear_state_cache()
        self.assertTrue(database_setup.has_initial_admin())

        self.assertEqual(mock_admin_queryset.return_value.exists.call_count, 2)


class OperationLogMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.middleware = OperationLogMiddleware(lambda request: HttpResponse('ok'))
        self.user = Mock(is_authenticated=True)

    @patch('apps.user.models.SystemLog.objects.create')
    def test_successful_page_get_does_not_write_an_operation_log(self, mock_create):
        request = RequestFactory().get('/customer/list/')
        request.user = self.user

        response = self.middleware.process_response(request, HttpResponse('ok'))

        self.assertEqual(response.status_code, 200)
        mock_create.assert_not_called()

    @patch('apps.user.models.SystemLog.objects.create')
    def test_successful_mutation_still_writes_an_operation_log(self, mock_create):
        request = RequestFactory().post('/customer/list/', {'name': '客户'})
        request.user = self.user

        response = self.middleware.process_response(request, HttpResponse('ok'))

        self.assertEqual(response.status_code, 200)
        mock_create.assert_called_once()


class SessionActivityRefreshTests(SimpleTestCase):
    def setUp(self):
        self.middleware = SessionMiddleware(lambda request: HttpResponse('ok'))
        self.request = RequestFactory().get('/customer/list/')
        self.request.user = SimpleNamespace(is_authenticated=True)
        self.request.session = MagicMock(session_key='session-key')

    @override_settings(SESSION_ACTIVITY_REFRESH_INTERVAL=300)
    def test_request_inside_refresh_interval_does_not_modify_session(
        self,
    ):
        self.request.session.get.return_value = int(time.time()) - 100

        self.middleware._refresh_session_activity(
            self.request,
            HttpResponse('ok'),
        )

        self.request.session.__setitem__.assert_not_called()

    @override_settings(SESSION_ACTIVITY_REFRESH_INTERVAL=300)
    def test_expired_refresh_interval_extends_authenticated_session(
        self,
    ):
        self.request.session.get.return_value = int(time.time()) - 300

        self.middleware._refresh_session_activity(
            self.request,
            HttpResponse('ok'),
        )

        self.request.session.__setitem__.assert_called_once_with(
            '_session_activity_refreshed_at',
            ANY,
        )


class DatabaseSetupConfigValidationTests(SimpleTestCase):
    def test_mysql_config_uses_server_sql_mode_when_no_custom_mode_is_supplied(self):
        config = build_database_config({
            'DATABASE_ENGINE': 'mysql',
            'DATABASE_HOST': '127.0.0.1',
            'DATABASE_PORT': '3306',
            'DATABASE_NAME': 'dtcall',
            'DATABASE_USER': 'root',
            'DATABASE_PASSWORD': 'secret',
        })

        self.assertNotIn('init_command', config['OPTIONS'])

    def test_malformed_database_url_raises_readable_error(self):
        with self.assertRaisesMessage(ValueError, 'DATABASE_URL格式不正确'):
            build_database_config({
                'DATABASE_URL': '://bad',
                'DATABASE_ENGINE': 'mysql',
            })

    def test_example_database_url_raises_readable_error(self):
        with self.assertRaisesMessage(ValueError, 'DATABASE_URL仍是示例值'):
            build_database_config({
                'DATABASE_URL': 'postgresql://user:password@127.0.0.1:5432/dtcall',
                'DATABASE_ENGINE': 'mysql',
            })

    def test_database_url_type_must_match_selected_engine(self):
        with self.assertRaisesMessage(ValueError, '数据库类型与下方选择不一致'):
            build_database_config({
                'DATABASE_URL': 'postgresql://real_user:real_password@127.0.0.1:5432/erp51mimu',
                'DATABASE_ENGINE': 'mysql',
            })

    def test_empty_database_engine_raises_readable_error_before_backend_import(self):
        with self.assertRaisesMessage(ValueError, '数据库类型不能为空'):
            test_database_config({'ENGINE': '', 'NAME': 'dtcall'})


class DatabaseSetupMigrationOutputTests(SimpleTestCase):
    @patch('apps.system.database_setup.run_base_migrations')
    @patch('apps.system.database_setup.get_database_state')
    def test_startup_migrates_configured_incomplete_database(
        self,
        mock_get_database_state,
        mock_run_base_migrations,
    ):
        from apps.system.database_setup import (
            DatabaseState,
            initialize_database_on_startup,
        )

        mock_get_database_state.return_value = DatabaseState(
            can_connect=True,
            has_tables=False,
        )

        with (
            patch.dict(
                os.environ,
                {
                    'DATABASE_ENGINE': 'sqlite',
                    'AUTO_MIGRATE_ON_STARTUP': 'True',
                    'DTCALL_SKIP_STARTUP_MIGRATE': '',
                },
                clear=False,
            ),
            patch('apps.system.database_setup.initialize_system_seed_data') as mock_seed_data,
        ):
            initialize_database_on_startup()

        mock_run_base_migrations.assert_called_once()
        mock_seed_data.assert_called_once_with()

    @patch('apps.system.database_setup.initialize_system_seed_data')
    @patch('apps.system.database_setup.get_database_state')
    def test_startup_repairs_missing_seed_data_when_schema_is_complete(
        self,
        mock_get_database_state,
        mock_seed_data,
    ):
        from apps.system.database_setup import DatabaseState, initialize_database_on_startup

        mock_get_database_state.return_value = DatabaseState(
            can_connect=True,
            has_tables=True,
        )
        with patch.dict(
            os.environ,
            {
                'DATABASE_ENGINE': 'sqlite',
                'AUTO_MIGRATE_ON_STARTUP': 'True',
                'DTCALL_SKIP_STARTUP_MIGRATE': '',
            },
            clear=False,
        ):
            self.assertFalse(initialize_database_on_startup())

        mock_seed_data.assert_called_once_with()

    @patch('apps.system.database_setup.call_command')
    @patch('apps.system.database_setup.get_database_state')
    def test_complete_schema_skips_database_migrations(
        self,
        mock_get_database_state,
        mock_call_command,
    ):
        from apps.system.database_setup import DatabaseState, run_base_migrations

        expected_state = DatabaseState(
            can_connect=True,
            has_tables=True,
            missing_tables=(),
            missing_columns={},
        )
        mock_get_database_state.return_value = expected_state

        state = run_base_migrations()

        self.assertEqual(state, expected_state)
        mock_call_command.assert_not_called()

    @patch('apps.system.database_setup.call_command')
    @patch('apps.system.database_setup.get_database_state')
    def test_migrations_resume_initial_schema_created_before_interruption(
        self,
        mock_get_database_state,
        mock_call_command,
    ):
        from apps.system.database_setup import DatabaseState, run_base_migrations

        initial_state = DatabaseState(can_connect=True, has_tables=False)
        complete_state = DatabaseState(can_connect=True, has_tables=True)
        mock_get_database_state.side_effect = [initial_state, complete_state, complete_state]

        run_base_migrations()

        self.assertTrue(mock_call_command.call_args.kwargs['fake_initial'])

    @patch('apps.system.database_setup.call_command')
    @patch('apps.system.database_setup.get_database_state')
    def test_migration_output_is_forwarded_to_progress_callback(
        self,
        mock_get_database_state,
        mock_call_command,
    ):
        from apps.system.database_setup import DatabaseState, run_base_migrations

        initial_state = DatabaseState(can_connect=True, has_tables=False)
        complete_state = DatabaseState(can_connect=True, has_tables=True)
        mock_get_database_state.side_effect = [initial_state, complete_state, complete_state]
        mock_call_command.side_effect = lambda *args, **kwargs: print(
            'Applying oa.0002_initial... OK'
        )
        progress = []

        run_base_migrations(progress_callback=progress.append)

        self.assertTrue(any('Applying oa.0002_initial' in line for line in progress))

    def test_schema_repair_skips_existing_auto_created_many_to_many_table(self):
        from apps.system.database_setup import _repair_schema_gaps

        through_meta = SimpleNamespace(
            auto_created=True,
            db_table='oa_approval_step_approvers',
        )
        field = SimpleNamespace(
            remote_field=SimpleNamespace(through=SimpleNamespace(_meta=through_meta))
        )
        model = SimpleNamespace(
            _meta=SimpleNamespace(
                db_table='oa_approval_step',
                local_many_to_many=[field],
                local_fields=[],
            )
        )
        tables = ['oa_approval_step_approvers']
        schema_editor = MagicMock()

        def create_model(created_model):
            self.assertEqual(created_model._meta.local_many_to_many, [])
            tables.append(created_model._meta.db_table)

        schema_editor.create_model.side_effect = create_model
        connection = MagicMock()
        connection.introspection.table_names.side_effect = lambda: list(tables)
        connection.schema_editor.return_value.__enter__.return_value = schema_editor

        with (
            patch('apps.system.database_setup.connections', {'default': connection}),
            patch('apps.system.database_setup._migration_models_by_table', return_value={
                'oa_approval_step': model,
            }),
            patch('apps.system.database_setup._table_columns', return_value=set()),
        ):
            _repair_schema_gaps()

        self.assertEqual(model._meta.local_many_to_many, [field])
        schema_editor.create_model.assert_called_once_with(model)

    def test_database_state_marks_missing_tables_or_columns_as_incomplete(self):
        from apps.system.database_setup import DatabaseState

        missing_table_state = DatabaseState(
            can_connect=True,
            has_tables=True,
            missing_tables=('customer_customer',),
        )
        missing_column_state = DatabaseState(
            can_connect=True,
            has_tables=True,
            missing_columns={'customer_customer': ('credit_code',)},
        )

        self.assertFalse(missing_table_state.is_schema_complete)
        self.assertFalse(missing_column_state.is_schema_complete)
        self.assertTrue(missing_table_state.needs_setup)
        self.assertTrue(missing_column_state.needs_setup)
    @patch('apps.system.database_setup.get_database_state')
    @patch('apps.system.database_setup.call_command')
    def test_migrations_do_not_depend_on_process_console(
        self,
        mock_call_command,
        mock_get_database_state,
    ):
        from apps.system.database_setup import DatabaseState, run_base_migrations

        class BrokenConsole:
            def write(self, value):
                raise OSError(22, 'Invalid argument')

            def flush(self):
                return None

        mock_call_command.side_effect = lambda *args, **kwargs: print('migration output')
        initial_state = DatabaseState(can_connect=True, has_tables=False)
        expected_state = DatabaseState(can_connect=True, has_tables=True)
        mock_get_database_state.side_effect = [
            initial_state,
            expected_state,
            expected_state,
        ]

        with patch('sys.stdout', BrokenConsole()), patch('sys.stderr', BrokenConsole()):
            state = run_base_migrations()

        self.assertEqual(state, expected_state)


class UpdateCenterPermissionTests(TestCase):
    @patch('apps.system.context_processors.cache')
    @patch('apps.system.version_service.check_for_updates')
    @patch('apps.system.version_service.get_current_commit')
    @patch('apps.system.version_service.get_current_version')
    def test_system_version_skips_update_check_for_anonymous_user(
        self,
        mock_get_current_version,
        mock_get_current_commit,
        mock_check_for_updates,
        mock_cache,
    ):
        request = RequestFactory().get('/')
        request.user = SimpleNamespace(
            is_authenticated=False,
            is_superuser=False,
            has_perm=Mock(return_value=False),
        )
        mock_cache.get.return_value = None
        mock_get_current_version.return_value = '1.0.0'
        mock_get_current_commit.return_value = 'abc1234'

        context = system_version(request)

        self.assertEqual(context['APP_UPDATE_INFO'], {'update_available': False})
        mock_check_for_updates.assert_not_called()

    @patch('apps.system.context_processors.cache')
    @patch('apps.system.version_service.check_for_updates')
    @patch('apps.system.version_service.get_current_commit')
    @patch('apps.system.version_service.get_current_version')
    def test_system_version_marks_config_admin_as_update_admin(
        self,
        mock_get_current_version,
        mock_get_current_commit,
        mock_check_for_updates,
        mock_cache,
    ):
        request = RequestFactory().get('/')
        request.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=False,
            has_perm=Mock(side_effect=lambda perm: perm == 'user.change_config'),
        )
        mock_cache.get.return_value = None
        mock_get_current_version.return_value = '1.0.0'
        mock_get_current_commit.return_value = 'abc1234'
        mock_check_for_updates.return_value = {'update_available': False}

        context = system_version(request)

        self.assertTrue(context['APP_UPDATE_ADMIN_VISIBLE'])

    @patch('apps.system.version_service.check_for_updates')
    @patch('apps.system.version_service.get_current_commit')
    @patch('apps.system.version_service.get_current_version')
    def test_system_version_does_not_perform_remote_update_check_during_page_render(
        self,
        mock_get_current_version,
        mock_get_current_commit,
        mock_check_for_updates,
    ):
        from django.core.cache import cache

        cache.delete('system_version_check')
        request = RequestFactory().get('/')
        request.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=True,
            has_perm=Mock(return_value=True),
        )
        mock_get_current_version.return_value = '1.0.0'
        mock_get_current_commit.return_value = 'abc1234'

        context = system_version(request)

        self.assertTrue(context['APP_UPDATE_ADMIN_VISIBLE'])
        self.assertEqual(context['APP_UPDATE_INFO'], {'update_available': False})
        mock_check_for_updates.assert_not_called()

    @patch('apps.system.context_processors.cache')
    @patch('apps.system.version_service.check_for_updates')
    @patch('apps.system.version_service.get_current_commit')
    @patch('apps.system.version_service.get_current_version')
    def test_system_version_hides_update_admin_controls_for_normal_user(
        self,
        mock_get_current_version,
        mock_get_current_commit,
        mock_check_for_updates,
        mock_cache,
    ):
        request = RequestFactory().get('/')
        request.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=False,
            has_perm=Mock(return_value=False),
        )
        mock_cache.get.return_value = None
        mock_get_current_version.return_value = '1.0.0'
        mock_get_current_commit.return_value = 'abc1234'
        mock_check_for_updates.return_value = {'update_available': False}

        context = system_version(request)

        self.assertFalse(context['APP_UPDATE_ADMIN_VISIBLE'])


class MenuPermissionMappingTests(TestCase):
    def test_enabled_local_menu_routes_have_configurable_permissions(self):
        from django.urls import resolve

        catalog = set(get_all_permission_codenames())
        for menu in system_menus.values():
            url = menu['src'].partition('?')[0]
            if menu['status'] != 1 or not url.startswith('/') or url.startswith('//'):
                continue
            with self.subTest(url=url):
                resolve(url)
                requirement = get_permission_from_src(url)
                codes = (requirement,) if isinstance(requirement, str) else requirement or ()
                self.assertTrue(any(code.rsplit('.', 1)[-1] in catalog for code in codes))

    def test_hr_and_advanced_finance_menu_nodes_are_configurable(self):
        catalog = set(get_all_permission_codenames())
        for url in ('/hrbp/positions/', '/hrbp/dashboard/', '/hrbp/screening/', '/hrbp/interviews/',
                    '/hrbp/exams/', '/hrbp/onboarding/', '/hrbp/config/', '/payroll/',
                    '/finance/payment/', '/finance/advanced/receivable/'):
            with self.subTest(url=url):
                self.assertIn(get_permission_from_src(url), catalog)

    def test_read_only_role_can_open_its_finance_page_but_not_payroll(self):
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType
        from apps.home.views import _build_menu_tree

        user = get_user_model().objects.create_user(username='finance-page-role', password='test-only-secret')
        content_type, _ = ContentType.objects.get_or_create(app_label='user', model='permission')
        perm, _ = Permission.objects.get_or_create(content_type=content_type, codename='view_payment', defaults={'name': '查看付款'})
        user.user_permissions.add(perm)
        menus = [Menu(id=90001, title='付款', src='/finance/payment/'), Menu(id=90002, title='薪资', src='/payroll/')]
        self.assertEqual(_build_menu_tree(menus, user.get_all_permissions(), False)[1], menus[:1])
        self.client.force_login(user)
        self.assertEqual(self.client.get('/finance/payment/').status_code, 200)
        denied = self.client.get('/payroll/')
        self.assertContains(denied, 'dtcall:access-denied', status_code=403)
        self.assertEqual(self.client.post('/payroll/periods/create/', HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 403)

    def test_menu_urls_map_to_expected_permissions(self):
        cases = {
            '/finance/': 'view_finance',
            '/finance/reimbursement/': 'view_reimbursement',
            '/finance/receiveinvoice/': 'view_receive_invoice',
            '/finance/payment/': 'view_payment',
            '/customer/followup/': 'view_follow_record',
            '/customer/callrecord/': 'view_call_record',
            '/customer/public/list/': 'view_public_customer',
            '/production/baseinfo/': 'view_production_baseinfo',
            '/production/data/source/': 'view_datacollection',
            '/production/equipment/monitor/': 'view_equipment_monitor',
            '/production/task/plan/': 'view_production_plan',
            '/supply-chain/': 'view_supply_chain_dashboard',
            '/supply-chain/forecast/': 'view_supply_chain_forecast',
            '/supply-chain/outsource/': 'view_supply_chain_outsource',
            '/supply-chain/pr-review/': 'view_supply_chain_pr_review',
            '/supply-chain/price-review/': 'view_supply_chain_price_review',
            '/supply-chain/sample/': 'view_supply_chain_sample',
            '/inventory/': 'view_inventory_dashboard',
            '/inventory/warehouse/': 'view_warehouse',
            '/inventory/stockin/': 'view_stock_in',
            '/inventory/stockout/': 'view_stock_out',
            '/inventory/transfer/': 'view_stock_transfer',
            '/inventory/check/': 'view_stock_check',
            '/inventory/purchase/': 'view_purchase_order',
            '/inventory/sales/': 'view_sales_order',
            '/contract/servicecategory/': 'view_service',
        }

        for src, expected in cases.items():
            with self.subTest(src=src):
                self.assertEqual(get_permission_from_src(src), expected)

    def test_customer_field_management_uses_any_field_view_permission(self):
        self.assertEqual(
            get_permission_from_src('/customer/field-management/'),
            (
                'view_customer_field',
                'view_customer_source',
                'view_customer_grade',
                'view_customer_intent',
                'view_follow_field',
                'view_order_field',
            ),
        )

    def test_customer_field_menus_are_consolidated(self):
        self.assertEqual(system_menus[1201]['title'], '客户字段管理')
        self.assertEqual(system_menus[1201]['src'], '/customer/field-management/')
        for menu_id in (1202, 1203, 1204, 1205, 1206):
            self.assertNotIn(menu_id, system_menus)

    def test_root_permissions_exist_in_permission_config(self):
        permission_codes = set(get_all_permission_codenames())
        self.assertIn('view_product', permission_codes)
        self.assertIn('view_finance', permission_codes)
        self.assertIn('view_customer', permission_codes)
        self.assertIn('view_production', permission_codes)
        self.assertIn('view_supply_chain_dashboard', permission_codes)
        self.assertIn('view_supply_chain_forecast', permission_codes)
        self.assertIn('view_inventory_dashboard', permission_codes)
        self.assertIn('approve_stock_transfer', permission_codes)
        self.assertIn('approve_stock_check', permission_codes)

    def test_inventory_menus_are_available_under_a_dedicated_module(self):
        self.assertEqual(system_menus[1710]['title'], '进销存管理')
        self.assertEqual(system_menus[1710]['pid_id'], 0)
        self.assertEqual(system_menus[1711]['src'], '/inventory/')
        self.assertEqual(system_menus[1718]['src'], '/inventory/stockin/')
        self.assertEqual(system_menus[1725]['src'], '/inventory/report/summary/')

    def test_contract_basedata_menus_are_split_to_top_level_basedata(self):
        self.assertEqual(system_menus[1690]['title'], '产品与采购')
        self.assertEqual(system_menus[1690]['pid_id'], 0)
        self.assertEqual(system_menus[1218]['pid_id'], 1690)
        self.assertEqual(system_menus[1219]['pid_id'], 1690)
        self.assertEqual(system_menus[1220]['pid_id'], 1690)
        self.assertEqual(system_menus[1231]['title'], '服务分类')
        self.assertEqual(system_menus[1231]['src'], '/contract/servicecategory/')
        self.assertEqual(system_menus[1231]['pid_id'], 1690)
        self.assertEqual(system_menus[1221]['pid_id'], 1690)
        self.assertEqual(system_menus[1222]['pid_id'], 1690)
        self.assertEqual(system_menus[1223]['pid_id'], 1690)

    def test_permission_nodes_move_contract_basedata_under_basedata_module(self):
        basedata_children = PERMISSION_NODES['basedata']['children']
        contract_children = PERMISSION_NODES['contract']['children']

        self.assertIn('product', basedata_children)
        self.assertIn('service', basedata_children)
        self.assertIn('supplier', basedata_children)
        self.assertIn('purchase_category', basedata_children)
        self.assertIn('purchase_item', basedata_children)
        self.assertNotIn('product', contract_children)
        self.assertNotIn('service', contract_children)
        self.assertNotIn('supplier', contract_children)
        self.assertNotIn('purchase_category', contract_children)
        self.assertNotIn('purchase_item', contract_children)


class MenuOrderAPIViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='menu_order_admin',
            password='test-pass-123',
            email='menu-order@example.com',
        )
        self.module = SystemModule.objects.create(
            name='菜单排序测试模块',
            code='menu-order-test-module',
            is_active=True,
        )
        self.client.force_login(self.user)

    def create_menu(self, title, sort, parent=None):
        return Menu.objects.create(
            title=title,
            src='/' + title + '/',
            sort=sort,
            pid=parent,
            module=self.module,
        )

    def test_reorders_only_the_requested_sibling_group(self):
        parent = self.create_menu('排序父菜单', 1)
        first = self.create_menu('排序子菜单一', 1, parent)
        second = self.create_menu('排序子菜单二', 2, parent)
        unaffected_parent = self.create_menu('另一父菜单', 2)
        unaffected_child = self.create_menu('另一子菜单', 1, unaffected_parent)
        cache.set(MENU_CACHE_VERSION_KEY, 40, None)

        response = self.client.post(
            reverse('system:menu:menu_order'),
            data={
                'menu_ids[]': [str(second.id), str(first.id)],
                'pid': str(parent.id),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'success')
        self.assertEqual(response.json()['data']['menu_cache_version'], 41)
        self.assertEqual(cache.get(MENU_CACHE_VERSION_KEY), 41)
        self.assertEqual(
            list(Menu.objects.filter(pid=parent).order_by('sort').values_list('id', flat=True)),
            [second.id, first.id],
        )
        unaffected_child.refresh_from_db()
        self.assertEqual(unaffected_child.sort, 1)

    def test_rejects_a_partial_sibling_group_without_changing_sort(self):
        parent = self.create_menu('排序父菜单', 1)
        first = self.create_menu('排序子菜单一', 1, parent)
        second = self.create_menu('排序子菜单二', 2, parent)

        response = self.client.post(
            reverse('system:menu:menu_order'),
            data={'menu_ids[]': [str(second.id)], 'pid': str(parent.id)},
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['status'], 'error')
        self.assertEqual(
            list(Menu.objects.filter(pid=parent).order_by('sort').values_list('id', flat=True)),
            [first.id, second.id],
        )

    def test_menu_list_keeps_dragging_scoped_to_a_parent_group(self):
        self.create_menu('顶级菜单', 1)
        response = self.client.get(reverse('system:menu:menu_list'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('data-parent-id=""', content)
        self.assertIn('function getSiblingRows(parentId)', content)
        self.assertIn('window.parent.postMessage({ type: \'menu_structure_updated\' }', content)

    def test_menu_cache_invalidation_can_be_coalesced_for_bulk_updates(self):
        cache.set(MENU_CACHE_VERSION_KEY, 70, None)

        with suspend_menu_cache_invalidation():
            self.create_menu('批量更新菜单', 1)

        self.assertEqual(cache.get(MENU_CACHE_VERSION_KEY), 70)

    def test_config_import_invalidates_each_menu_cache_once(self):
        from apps.system.menu_sync import sync_menus_from_config

        cache.set(MENU_CACHE_VERSION_KEY, 80, None)
        cache.set(MODULE_CACHE_VERSION_KEY, 80, None)

        result = sync_menus_from_config(delete_extra=True)

        self.assertEqual(result['errors'], [])
        self.assertEqual(cache.get(MENU_CACHE_VERSION_KEY), 81)
        self.assertEqual(cache.get(MODULE_CACHE_VERSION_KEY), 81)


class UpdateCenterServiceTests(TestCase):
    def test_release_version_cannot_escape_release_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(ValueError):
                release_dir('../outside', root=Path(temp_dir))

    def test_release_manifest_requires_safe_version(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            staging = Path(temp_dir)
            (staging / 'compose').mkdir()
            (staging / 'compose' / 'docker-compose.yml').write_text('services: {}')

            result = validate_release_manifest(
                {'version': '../outside'}, staging
            )

            self.assertFalse(result['success'])
    @patch('apps.system.update_center_service.updater_runtime_root')
    def test_release_package_rejects_zip_path_traversal(self, mock_runtime_root):
        with tempfile.TemporaryDirectory() as temp_dir:
            runtime_root = Path(temp_dir)
            mock_runtime_root.return_value = runtime_root
            package = runtime_root / 'malicious.zip'
            with zipfile.ZipFile(package, 'w') as archive:
                archive.writestr('../outside.txt', 'must not be extracted')

            result = extract_release_package(package)

            self.assertFalse(result['success'])
            self.assertFalse((runtime_root / 'outside.txt').exists())

    @patch('apps.system.update_center_service.updater_runtime_root')
    def test_release_package_extracts_nested_files(self, mock_runtime_root):
        with tempfile.TemporaryDirectory() as temp_dir:
            runtime_root = Path(temp_dir)
            mock_runtime_root.return_value = runtime_root
            package = runtime_root / 'release.zip'
            with zipfile.ZipFile(package, 'w') as archive:
                archive.writestr('compose/docker-compose.yml', 'services: {}')

            result = extract_release_package(package)

            self.assertTrue(result['success'])
            self.assertEqual(
                (
                    Path(result['staging_dir'])
                    / 'compose' / 'docker-compose.yml'
                ).read_text(),
                'services: {}',
            )

    @patch('apps.system.version_service.get_system_health')
    def test_anonymous_release_health_endpoint_is_available_to_update_agent(
        self, mock_get_system_health
    ):
        mock_get_system_health.return_value = {
            'status': 'healthy',
            'version': '2026.08.12.9',
            'commit': 'test-build',
        }
        request = RequestFactory().get('/system/version/health/')
        request.user = AnonymousUser()

        response = PermissionMiddleware(update_health_api)(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {
            'status': 'healthy',
            'version': '2026.08.12.9',
            'commit': 'test-build',
        })

    @patch('apps.system.update_center_service.requests.get')
    def test_healthcheck_uses_web_service_by_default_inside_docker(self, mock_get):
        mock_get.return_value = SimpleNamespace(
            ok=True,
            status_code=200,
            headers={'content-type': 'application/json'},
            json=lambda: {
                'status': 'healthy',
                'version': '2026.08.12.9',
                'commit': 'test-build',
            },
        )

        result = run_healthcheck(timeout_seconds=1, interval_seconds=0)

        self.assertTrue(result['success'])
        mock_get.assert_called_once_with(
            'http://web:8000/system/version/health/', timeout=8
        )

    @patch('apps.system.update_center_service.requests.get')
    def test_healthcheck_rejects_a_running_build_that_does_not_match_release(self, mock_get):
        mock_get.return_value = SimpleNamespace(
            ok=True,
            status_code=200,
            headers={'content-type': 'application/json'},
            json=lambda: {
                'status': 'healthy',
                'version': '2026.08.12.7',
                'commit': 'old-build',
            },
        )

        result = run_healthcheck(
            url='http://health.test/',
            timeout_seconds=1,
            interval_seconds=0,
            expected_version='2026.08.12.7',
            expected_build='new-build',
        )

        self.assertFalse(result['success'])
        self.assertIn('运行构建不匹配', result['error'])

    @patch('apps.system.update_center_service.finalize_staged_release')
    @patch('apps.system.update_center_service.extract_release_package')
    @patch('apps.system.update_center_service.verify_release_package')
    @patch('apps.system.update_center_service.download_release_package')
    @patch('apps.system.update_center_service.fetch_latest_release_info')
    @patch('apps.system.update_center_service.check_for_updates')
    @patch('apps.system.update_center_service.get_current_version')
    def test_online_update_fetches_exact_target_release_when_target_version_is_provided(
        self,
        mock_get_current_version,
        mock_check_for_updates,
        mock_fetch_latest_release_info,
        mock_download_release_package,
        mock_verify_release_package,
        mock_extract_release_package,
        mock_finalize_staged_release,
    ):
        mock_get_current_version.return_value = '1.0.0'
        mock_check_for_updates.return_value = {
            'latest_version': '1.2.0',
            'release': {
                'version': '1.2.0',
                'packageUrl': 'https://www.dtcall.cn/releases/1.2.0.zip',
                'checksum': 'sha256:latest',
            },
        }
        mock_fetch_latest_release_info.return_value = {
            'release': {
                'version': '1.1.0',
                'packageUrl': 'https://www.dtcall.cn/releases/1.1.0.zip',
                'checksum': 'sha256:target',
            }
        }
        mock_download_release_package.return_value = {'success': True, 'file': '/tmp/release.zip'}
        mock_verify_release_package.return_value = {'success': True}
        mock_extract_release_package.return_value = {'success': True, 'staging_dir': '/tmp/staging'}
        mock_finalize_staged_release.return_value = {'success': True, 'new_version': '1.1.0'}

        perform_online_update(target_version='1.1.0')

        mock_fetch_latest_release_info.assert_called_once_with(
            version='1.0.0',
            channel=None,
            platform=None,
            release_version='1.1.0',
        )
