import json

from django.conf import settings
from django.core.cache import cache
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.system.context_processors import get_menus
from apps.system.decorators.module_check import get_module_from_request
from apps.system.middleware.module_access_middleware import ModuleAccessMiddleware
from apps.system.services.module_service import ModuleStateError, set_module_active
from apps.user.models import Menu, SystemLog, SystemModule


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
    }
]


def module_fixture(code, name, is_active=True):
    module, _ = SystemModule.objects.update_or_create(
        code=code,
        defaults={'name': name, 'is_active': is_active, 'parent': None},
    )
    return module


class ModuleStateServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='module-admin',
            password='test-pass-123',
            email='module@example.com',
        )

    def test_protected_core_module_cannot_be_disabled(self):
        module = module_fixture('system', '系统管理')

        with self.assertRaisesMessage(ModuleStateError, '核心模块'):
            set_module_active(module, False, actor=self.user)

        module.refresh_from_db()
        self.assertTrue(module.is_active)

    def test_active_dependent_prevents_disabling_dependency(self):
        approval = module_fixture('approval', '审批流程')
        module_fixture('contract', '合同管理')

        with self.assertRaisesMessage(ModuleStateError, '合同管理'):
            set_module_active(approval, False, actor=self.user)

        approval.refresh_from_db()
        self.assertTrue(approval.is_active)

    def test_disabled_dependency_prevents_enabling_module(self):
        approval = module_fixture('approval', '审批流程', is_active=False)
        contract = module_fixture('contract', '合同管理', is_active=False)

        with self.assertRaisesMessage(ModuleStateError, '审批流程'):
            set_module_active(contract, True, actor=self.user)

        contract.refresh_from_db()
        self.assertFalse(contract.is_active)

    def test_successful_state_change_persists_audit_log(self):
        module = module_fixture('production', '生产管理')

        set_module_active(module, False, actor=self.user, ip_address='127.0.0.1')

        module.refresh_from_db()
        self.assertFalse(module.is_active)
        log = SystemLog.objects.get(module='功能模块管理', action__contains='生产管理')
        self.assertEqual(log.log_type, 'update')
        self.assertIn('禁用', log.action)
        self.assertEqual(log.ip_address, '127.0.0.1')


class ModuleAccessTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.factory = RequestFactory()
        self.user = get_user_model().objects.create_superuser(
            username='route-admin',
            password='test-pass-123',
            email='route@example.com',
        )
        self.customer = module_fixture('customer', '客户管理', is_active=False)

    def test_disabled_module_route_is_blocked_for_superuser(self):
        middleware = ModuleAccessMiddleware(lambda request: HttpResponse('业务页面'))
        request = self.factory.get('/customer/list/')
        request.user = self.user

        response = middleware(request)

        self.assertEqual(response.status_code, 403)
        self.assertIn('客户管理', response.content.decode())

    def test_module_state_lookup_is_cached_after_first_query(self):
        cache.clear()
        request = self.factory.get('/customer/list/')
        with self.assertNumQueries(1):
            first = get_module_from_request(request)
        with self.assertNumQueries(0):
            second = get_module_from_request(request)
        self.assertEqual(first.pk, second.pk)
        self.assertFalse(second.is_active)

    def test_disabled_module_ajax_route_returns_structured_error(self):
        middleware = ModuleAccessMiddleware(lambda request: HttpResponse('业务页面'))
        request = self.factory.get(
            '/customer/list/', HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        request.user = self.user

        response = middleware(request)

        self.assertEqual(response.status_code, 403)
        payload = json.loads(response.content)
        self.assertEqual(payload['code'], 403)
        self.assertEqual(payload['data']['module_code'], 'customer')

    def test_disabled_module_menus_are_suppressed_for_superuser(self):
        Menu.objects.create(
            title='客户管理', src='/customer/list/', module=self.customer, status=1
        )
        request = self.factory.get('/home/main/')
        request.user = self.user

        context = get_menus(request)

        self.assertNotIn(
            '/customer/list/',
            [menu.src for menu in context['menus']],
        )


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class ModuleToggleEndpointTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='toggle-admin',
            password='test-pass-123',
            email='toggle@example.com',
        )
        self.client.force_login(self.user)

    def test_toggle_endpoint_changes_module_state(self):
        module = module_fixture('production', '生产管理')

        response = self.client.post(
            reverse('system:module_toggle', args=[module.pk]),
            {'is_active': 'false'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        module.refresh_from_db()
        self.assertFalse(module.is_active)

    def test_module_page_exposes_switches_and_dependency_reasons(self):
        module_fixture('approval', '审批流程')
        module_fixture('contract', '合同管理')

        response = self.client.get(reverse('system:module_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'module-switch')
        self.assertContains(response, '合同管理依赖审批流程')
