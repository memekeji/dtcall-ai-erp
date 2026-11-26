import json
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import connection
from django.test import (
    RequestFactory,
    SimpleTestCase,
    TestCase,
    override_settings,
)
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.home.views import quick_menus
from apps.user.models import Menu, SystemModule


@override_settings(
    STORAGES={
        'default': {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
        },
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    },
)
class UserQuickMenuViewTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.module = SystemModule.objects.create(
            name='测试模块',
            code='quick-menu-test',
            is_active=True,
        )

    def create_user(self, username='quick_menu_user', is_superuser=False):
        return self.user_model.objects.create_user(
            username=username,
            password='test-pass-123',
            is_superuser=is_superuser,
            is_staff=True,
        )

    def create_menu(self, title, src, sort=1, status=1, module=None):
        return Menu.objects.create(
            title=title,
            src=src,
            sort=sort,
            status=status,
            module=module or self.module,
        )

    def test_menu_usage_endpoint_creates_and_increments_preference(self):
        user = self.create_user(username='usage_user', is_superuser=True)
        menu = self.create_menu('员工管理', '/user/employee/')
        self.client.force_login(user)

        response = self.client.post(
            reverse('home:menu_usage'),
            data=json.dumps({'menu_id': menu.id}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            user.menu_preferences.get(menu=menu).use_count,
            1,
        )

        response = self.client.post(
            reverse('home:menu_usage'),
            data=json.dumps({'menu_id': menu.id}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        preference = user.menu_preferences.get(menu=menu)
        self.assertEqual(preference.use_count, 2)
        self.assertIsNotNone(preference.last_used_at)

    def test_pin_endpoint_toggles_pin_status(self):
        user = self.create_user(username='pin_user', is_superuser=True)
        menu = self.create_menu('消息中心', '/message/conversations/page/')
        self.client.force_login(user)

        response = self.client.post(
            reverse('home:quick_menu_pin'),
            data=json.dumps({'menu_id': menu.id, 'is_pinned': True}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        preference = user.menu_preferences.get(menu=menu)
        self.assertTrue(preference.is_pinned)

        response = self.client.post(
            reverse('home:quick_menu_pin'),
            data=json.dumps({'menu_id': menu.id, 'is_pinned': False}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        preference.refresh_from_db()
        self.assertFalse(preference.is_pinned)

    def test_quick_menu_endpoint_groups_pinned_and_frequent_without_duplicates(self):
        user = self.create_user(username='group_user', is_superuser=True)
        pinned_menu = self.create_menu('员工管理', '/user/employee/', sort=1)
        frequent_menu = self.create_menu('消息中心', '/message/conversations/page/', sort=2)
        another_menu = self.create_menu('工作台', '/home/main/', sort=3)
        self.client.force_login(user)

        pinned_preference = user.menu_preferences.create(
            menu=pinned_menu,
            use_count=12,
            is_pinned=True,
            last_used_at=timezone.now(),
        )
        user.menu_preferences.create(
            menu=frequent_menu,
            use_count=9,
            last_used_at=timezone.now() - timedelta(minutes=5),
        )
        user.menu_preferences.create(
            menu=another_menu,
            use_count=3,
            last_used_at=timezone.now() - timedelta(minutes=10),
        )

        response = self.client.get(reverse('home:quick_menus'))

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode())
        pinned_ids = [item['id'] for item in payload['pinned_menus']]
        frequent_ids = [item['id'] for item in payload['frequent_menus']]

        self.assertEqual(pinned_ids, [pinned_menu.id])
        self.assertNotIn(pinned_menu.id, frequent_ids)
        self.assertEqual(frequent_ids, [frequent_menu.id, another_menu.id])
        self.assertEqual(payload['pinned_menus'][0]['use_count'], pinned_preference.use_count)

    def test_quick_menu_endpoint_filters_out_inaccessible_and_disabled_menus(self):
        user = self.create_user(username='filter_user', is_superuser=False)
        accessible_menu = self.create_menu('员工管理', '/user/employee/', sort=1)
        inaccessible_menu = self.create_menu('消息中心', '/message/conversations/page/', sort=2)
        disabled_menu = self.create_menu('停用菜单', '/home/main/', sort=3, status=0)
        inactive_module = SystemModule.objects.create(
            name='停用模块',
            code='inactive-quick-menu-test',
            is_active=False,
        )
        inactive_menu = self.create_menu(
            '停用模块菜单',
            '/home/dashboard/',
            sort=4,
            module=inactive_module,
        )
        user.user_permissions.add(Permission.objects.get(codename='view_employee'))

        user.menu_preferences.create(menu=accessible_menu, use_count=5, last_used_at=timezone.now())
        user.menu_preferences.create(menu=inaccessible_menu, use_count=7, last_used_at=timezone.now())
        user.menu_preferences.create(menu=disabled_menu, use_count=9, last_used_at=timezone.now())
        user.menu_preferences.create(menu=inactive_menu, use_count=11, last_used_at=timezone.now())

        request = RequestFactory().get(reverse('home:quick_menus'))
        request.user = user
        response = quick_menus(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode())
        returned_ids = {
            item['id']
            for item in payload['pinned_menus'] + payload['frequent_menus']
        }

        self.assertEqual(returned_ids, {accessible_menu.id})

    def test_main_page_uses_flow_layout_for_quick_menu_header(self):
        user = self.create_user(username='layout_user', is_superuser=True)
        self.client.force_login(user)

        response = self.client.get(reverse('home:main'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('grid-template-columns: var(--dt-sidebar-width) minmax(0, 1fr) auto;', content)
        self.assertIn('height: 60px;', content)
        self.assertIn('z-index: 1200;', content)
        self.assertIn('padding: 0 24px 0 20px;', content)
        self.assertIn('grid-column: 2;', content)
        self.assertIn('grid-column: 3;', content)
        self.assertIn('id="quickMenuManageBtn"', content)
        self.assertContains(response, 'id="menuSearchDialog"', count=1)
        self.assertContains(response, 'id="menuSearchInput"', count=1)
        self.assertContains(response, 'id="current-tab-refresh"', count=1)
        self.assertIn(
            '/static/js/home.js?v=20261112-navigation',
            content,
        )

    def test_embedded_main_page_does_not_render_shell_navigation(self):
        user = self.create_user(username='embedded_user', is_superuser=True)
        self.client.force_login(user)

        response = self.client.get(reverse('home:main'), {'embedded': '1'})

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="menuSearchDialog"')
        self.assertNotContains(response, 'id="current-tab-refresh"')
        self.assertNotContains(response, '/static/js/home.js?')

    def test_sidebar_menu_icon_does_not_require_a_matching_static_file(self):
        user = self.create_user(username='missing_icon_user', is_superuser=True)
        self.create_menu('部门管理', '/department/', sort=1)
        self.client.force_login(user)

        response = self.client.get(reverse('home:main'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(
            f"/static/img/icon/{quote('功能节点.png')}",
            content,
        )
        self.assertNotIn(quote('部门管理.png'), content)

    def test_menu_tree_does_not_load_parent_menus_one_by_one(self):
        from apps.home.views import _get_menus_for_user

        user = self.create_user(username='menu_query_user', is_superuser=True)
        parent = self.create_menu('客户管理', 'javascript:;', sort=1)
        Menu.objects.create(
            title='客户列表',
            src='/customer/list/',
            sort=2,
            module=self.module,
            pid=parent,
        )
        request = RequestFactory().get(reverse('home:main'))
        request.user = user

        with CaptureQueriesContext(connection) as queries:
            _get_menus_for_user(request)

        parent_queries = [
            query['sql'] for query in queries.captured_queries
            if 'FROM "system_menu"' in query['sql']
            and 'WHERE "system_menu"."id" =' in query['sql']
        ]
        self.assertEqual(parent_queries, [])

    def test_menu_navigation_returns_the_latest_menu_order_fragment(self):
        user = self.create_user(username='menu_navigation_user', is_superuser=True)
        first = self.create_menu('菜单导航一', '/menu-navigation-first/', sort=9002)
        second = self.create_menu('菜单导航二', '/menu-navigation-second/', sort=9001)
        self.client.force_login(user)

        response = self.client.get(reverse('home:menu_navigation'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(f'data-menu-id="{first.id}"', content)
        self.assertIn(f'data-menu-id="{second.id}"', content)
        self.assertLess(content.index('菜单导航二'), content.index('菜单导航一'))

    def test_tab_context_menu_dismisses_on_embedded_page_focus_and_escape(self):
        source_path = os.path.join(
            settings.BASE_DIR,
            'static',
            'js',
            'home.js',
        )
        with open(source_path, encoding='utf-8') as source_file:
            source = source_file.read()

        self.assertIn("document.addEventListener('pointerdown'", source)
        self.assertIn("window.addEventListener('blur'", source)
        self.assertIn("document.activeElement.tagName === 'IFRAME'", source)
        self.assertIn("e.key === 'Escape'", source)

    def test_workbench_iframe_urls_mark_embedded_pages(self):
        source_path = os.path.join(
            settings.BASE_DIR,
            'static',
            'js',
            'home.js',
        )
        with open(source_path, encoding='utf-8') as source_file:
            source = source_file.read()

        self.assertIn("parsed.searchParams.set('embedded', '1');", source)

    def test_quick_menu_list_allows_horizontal_scroll(self):
        user = self.create_user(username='scroll_user', is_superuser=True)
        self.client.force_login(user)

        response = self.client.get(reverse('home:main'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('.quick-menu-list', content)
        self.assertIn('overflow-x: auto;', content)
        self.assertIn('overflow: hidden;', content)

    def test_quick_menu_groups_do_not_force_equal_column_width(self):
        user = self.create_user(username='column_user', is_superuser=True)
        self.client.force_login(user)

        response = self.client.get(reverse('home:main'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn('flex: 1 1 0', content)

    def test_quick_menu_list_has_visible_scrollbar(self):
        user = self.create_user(username='scrollbar_user', is_superuser=True)
        self.client.force_login(user)

        response = self.client.get(reverse('home:main'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        # Extract .quick-menu-list CSS block to verify scrollbar hiding is removed
        idx_list = content.find('.quick-menu-list {')
        idx_next = content.find('.quick-menu-item {', idx_list) if idx_list >= 0 else -1
        if idx_list >= 0 and idx_next >= 0:
            block = content[idx_list:idx_next]
            self.assertNotIn('scrollbar-width: none', block)
            self.assertIn('overflow-x: auto;', block)
        else:
            self.assertIn('overflow-x: auto;', content)

    def test_serialize_quick_menu_includes_icon_field(self):
        user = self.create_user(username='icon_user', is_superuser=True)
        menu = self.create_menu('员工管理', '/user/employee/')
        self.client.force_login(user)

        preference = user.menu_preferences.create(
            menu=menu,
            use_count=5,
            last_used_at=timezone.now(),
        )
        response = self.client.get(reverse('home:quick_menus'))

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode())
        frequent = payload.get('frequent_menus', [])
        self.assertTrue(len(frequent) > 0)
        first_menu = frequent[0]
        self.assertIn('icon', first_menu)
        self.assertEqual(first_menu['icon'], menu.icon)


class DashboardScreenNavigationTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username='dashboard_screen_user',
            password='test-pass-123',
            is_superuser=True,
            is_staff=True,
        )
        self.client.force_login(user)

    def test_dashboard_navigation_switches_content_panels_in_place(self):
        response = self.client.get(reverse('home:dashboard'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        for screen in ('overview', 'finance', 'business', 'production'):
            with self.subTest(screen=screen):
                self.assertIn(
                    f'data-dashboard-target="{screen}"',
                    content,
                )
                self.assertIn(
                    f'data-dashboard-panel="{screen}"',
                    content,
                )
        for route_name in (
            'home:finance_dashboard',
            'home:business_dashboard',
            'home:production_dashboard',
        ):
            with self.subTest(route_name=route_name):
                self.assertIn(
                    f'data-src="{reverse(route_name)}?embedded=1"',
                    content,
                )
        self.assertIn('event.preventDefault()', content)

    def test_cached_dashboard_does_not_repeat_metric_queries(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client.get(reverse('home:dashboard'))

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('home:dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 10)

    def test_embedded_dashboards_hide_standalone_navigation(self):
        for route_name in (
            'home:finance_dashboard',
            'home:business_dashboard',
            'home:production_dashboard',
        ):
            with self.subTest(route_name=route_name):
                response = self.client.get(
                    reverse(route_name),
                    {'embedded': '1'},
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'dashboard-embedded')
                self.assertNotContains(response, '返回总览')
                self.assertNotContains(response, 'data-bi-filter')

    def test_dashboard_uses_one_filter_and_keeps_screen_when_filtering(self):
        response = self.client.get(
            reverse('home:dashboard'),
            {
                'screen': 'finance',
                'start_date': '2026-01-01',
                'end_date': '2026-01-31',
                'department': 'all',
            },
        )

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertEqual(content.count('data-bi-filter'), 1)
        self.assertIn('data-dashboard-screen-input', content)
        self.assertIn("getCurrentScreen", content)
        self.assertIn("sessionStorage.getItem(dashboardScreenStorageKey)", content)
        self.assertIn("sessionStorage.setItem(dashboardScreenStorageKey, screen)", content)
        self.assertIn("target.searchParams.set(name, field.value)", content)
        self.assertIn("currentUrl.searchParams.set('screen', screen)", content)


class DigitalHumanTemplateTests(SimpleTestCase):
    def test_user_dropdown_remains_visible_from_header(self):
        project_root = Path(settings.BASE_DIR)
        template = (project_root / 'templates' / 'home' / 'base.html').read_text(encoding='utf-8')

        self.assertIn('overflow: visible;', template)
        self.assertIn('onclick="toggleUserDropdown(event)"', template)
        self.assertIn('id="userDropdown"', template)
        self.assertIn('if (!dropdown) return;', template)

    def test_cartoon_digital_human_controls_and_asset_are_present(self):
        project_root = Path(settings.BASE_DIR)
        template = (project_root / 'templates' / 'home' / 'base.html').read_text(encoding='utf-8')

        self.assertTrue((project_root / 'static' / 'img' / 'digital-assistant-girl.png').is_file())
        for marker in (
            'digitalHumanGreetBtn',
            'digitalHumanHideBtn',
            'digitalHumanRestore',
            'setDigitalHumanVisible',
            'setDigitalHumanMood',
            'dtcall_digital_human_hidden',
            'window.aiAgent.openAIAssistant',
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, template)
