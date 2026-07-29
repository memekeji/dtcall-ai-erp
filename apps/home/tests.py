import json
from decimal import Decimal
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.home.views import quick_menus
from apps.contract.models import Contract
from apps.customer.models import Customer, CustomerOrder, FollowRecord
from apps.user.models import Menu, SystemModule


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
        self.assertIn("home.js' %}?v=20260708-quick-menu-icon-sync", content)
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


class BusinessDashboardViewTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.password = 'test-pass-123'
        self.superuser = self.user_model.objects.create_user(
            username='sales-admin',
            password=self.password,
            is_superuser=True,
            is_staff=1,
            name='销售总监',
        )
        self.owner = self.user_model.objects.create_user(
            username='sales-owner',
            password=self.password,
            is_staff=1,
            name='客户经理A',
        )
        self.other_owner = self.user_model.objects.create_user(
            username='sales-owner-b',
            password=self.password,
            is_staff=1,
            name='客户经理B',
        )

    def _create_customer(self, **kwargs):
        payload = {
            'name': '华东客户',
            'belong_uid': self.owner.id,
            'province': '上海',
            'industry_id': 1,
            'intent_status': 2,
            'services_id': 3,
            'follow_time': int(timezone.now().timestamp()),
            'next_time': int((timezone.now() + timedelta(days=1)).timestamp()),
        }
        payload.update(kwargs)
        return Customer.objects.create(**payload)

    def _create_order(self, customer, **kwargs):
        payload = {
            'customer': customer,
            'order_number': f'ORD-{customer.id}-{CustomerOrder.objects.count() + 1}',
            'product_name': '智能外呼套餐',
            'amount': Decimal('12000.00'),
            'order_date': timezone.now().date(),
            'status': 'confirmed',
            'finance_status': 'pending',
            'invoice_request_status': 'requested',
            'create_user': self.owner,
        }
        payload.update(kwargs)
        return CustomerOrder.objects.create(**payload)

    def test_business_dashboard_renders_merged_sales_cockpit(self):
        customer = self._create_customer(ai_score=88.5)
        self._create_order(customer)
        Contract.objects.create(
            name='年度服务合同',
            code='HT-2026-001',
            customer_id=customer.id,
            customer=customer.name,
            admin_id=self.owner.id,
            sign_time=int(timezone.now().timestamp()),
            cost=Decimal('30000.00'),
            check_status=2,
            check_time=int(timezone.now().timestamp()),
        )
        FollowRecord.objects.create(
            customer=customer,
            follow_type='phone',
            content='已确认采购窗口，本周推进报价。',
            follow_user=self.owner,
        )

        self.client.force_login(self.superuser)
        response = self.client.get(reverse('home:business_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '销售驾驶舱')
        self.assertContains(response, '客户转化漏斗')
        self.assertContains(response, '最近跟进')
        self.assertEqual(response.context['sales_summary']['total_customers'], 1)
        self.assertEqual(response.context['sales_summary']['opportunity_customers'], 1)
        self.assertEqual(response.context['sales_summary']['signed_customers'], 1)
        self.assertEqual(len(response.context['metric_cards']), 6)
        self.assertEqual(response.context['sales_ranking'][0]['name'], '客户经理A')
        self.assertEqual(response.context['recent_orders'][0]['customer_name'], '华东客户')

    def test_business_dashboard_respects_customer_scope_for_normal_user(self):
        visible_customer = self._create_customer(name='可见客户')
        hidden_customer = self._create_customer(
            name='不可见客户',
            belong_uid=self.other_owner.id,
            province='北京',
            next_time=int((timezone.now() + timedelta(days=2)).timestamp()),
        )
        self._create_order(visible_customer, amount=Decimal('5000.00'))
        self._create_order(
            hidden_customer,
            amount=Decimal('9000.00'),
            order_number='ORD-HIDDEN-1',
            create_user=self.other_owner,
        )

        self.client.force_login(self.owner)
        response = self.client.get(reverse('home:business_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['sales_summary']['total_customers'], 1)
        self.assertEqual(response.context['sales_summary']['current_month_order_amount'], 5000.00)
        recent_customer_names = [item['customer_name'] for item in response.context['recent_orders']]
        self.assertEqual(recent_customer_names, ['可见客户'])
