import json
from datetime import datetime, timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.contract.models import Contract
from apps.customer.models import Customer, CustomerOrder
from apps.department.models import Department
from apps.finance.models import Expense, Income
from apps.home.dashboard_metrics import (
    build_finance_metrics,
    build_production_metrics,
    resolve_dashboard_filters,
)
from apps.home.views import _dashboard_cache_key
from apps.production.models import ProductionPlan, ProductionProcedure, ProductionTask
from apps.user.models import Admin


class DashboardFilterTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = Admin.objects.create_user(
            username="bi-user",
            password="test-pass-123",
            did=10,
            auth_dids="10,11",
        )

    def test_rejects_department_outside_user_scope(self):
        request = self.factory.get("/dashboard/finance/", {"department": "99"})
        request.user = self.user

        with self.assertRaises(PermissionDenied):
            resolve_dashboard_filters(request)

    def test_parses_inclusive_date_range_and_allowed_department(self):
        request = self.factory.get(
            "/dashboard/finance/",
            {
                "start_date": "2026-07-01",
                "end_date": "2026-07-15",
                "department": "11",
            },
        )
        request.user = self.user

        filters = resolve_dashboard_filters(request)

        self.assertEqual(filters.start.date().isoformat(), "2026-07-01")
        self.assertEqual(filters.end.date().isoformat(), "2026-07-16")
        self.assertEqual(filters.department_id, 11)

    def test_dashboard_cache_key_isolated_by_database_and_account_generation(self):
        filters = self._filters_for_cache_key()
        first = _dashboard_cache_key(
            self.user,
            filters,
            {'ENGINE': 'django.db.backends.mysql', 'NAME': 'erp_a', 'HOST': 'db-a', 'PORT': '3306', 'USER': 'erp'},
        )
        second = _dashboard_cache_key(
            self.user,
            filters,
            {'ENGINE': 'django.db.backends.mysql', 'NAME': 'erp_b', 'HOST': 'db-b', 'PORT': '3306', 'USER': 'erp'},
        )
        self.assertNotEqual(first, second)

    def _filters_for_cache_key(self):
        request = self.factory.get('/dashboard/', {'start_date': '2026-07-01', 'end_date': '2026-07-31'})
        request.user = self.user
        return resolve_dashboard_filters(request)


class FinanceDashboardMetricTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-bi-user",
            password="test-pass-123",
            did=10,
            auth_dids="10",
        )
        self.factory = RequestFactory()

    def _filters(self):
        request = self.factory.get(
            "/dashboard/finance/",
            {"start_date": "2026-07-01", "end_date": "2026-07-31"},
        )
        request.user = self.user
        return resolve_dashboard_filters(request)

    def test_metrics_apply_date_and_department_scope_without_invented_profit(self):
        inside = Contract.objects.create(
            code="BI-IN",
            name="范围内合同",
            customer="客户甲",
            cost=Decimal("1200"),
            did=10,
            admin_id=self.user.pk,
            check_status=2,
        )
        outside = Contract.objects.create(
            code="BI-OUT",
            name="范围外合同",
            customer="客户乙",
            cost=Decimal("9000"),
            did=99,
            admin_id=999,
            check_status=2,
        )
        Contract.objects.filter(pk__in=[inside.pk, outside.pk]).update(
            create_time=datetime(2026, 7, 10)
        )
        Expense.objects.create(
            code="EXP-IN",
            admin_id=self.user.pk,
            did=10,
            cost=Decimal("200"),
            create_time=int(datetime(2026, 7, 11).timestamp()),
        )
        Income.objects.create(
            invoice_id=0,
            amount=Decimal("5000"),
            income_date=timezone.now(),
            create_time=int(datetime(2026, 6, 20).timestamp()),
        )

        metrics = build_finance_metrics(self.user, self._filters())

        self.assertEqual(metrics["revenue"], 1200.0)
        self.assertEqual(metrics["expense"], 200.0)
        self.assertEqual(metrics["net_cash_flow"], 1000.0)
        self.assertIsNone(metrics["gross_profit"])

    def test_empty_range_reports_empty_state(self):
        metrics = build_finance_metrics(self.user, self._filters())

        self.assertEqual(json.loads(metrics["income_expense_trend"]["income"]), [0.0])


class ProductionDashboardMetricTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="production-bi-user",
            password="test-pass-123",
            did=20,
            auth_dids="20",
        )
        self.department = Department.objects.create(name="制造中心")
        self.user.did = self.department.pk
        self.user.auth_dids = str(self.department.pk)
        self.user.save(update_fields=["did", "auth_dids"])
        self.factory = RequestFactory()

    def test_quality_rates_are_calculated_from_real_task_quantities(self):
        now = timezone.now()
        procedure = ProductionProcedure.objects.create(
            name="装配",
            code="PROC-BI",
            department=self.department,
            creator=self.user,
        )
        plan = ProductionPlan.objects.create(
            name="七月计划",
            code="PLAN-BI",
            quantity=100,
            unit="件",
            plan_start_date=now.date(),
            plan_end_date=(now + timedelta(days=5)).date(),
            department=self.department,
            manager=self.user,
            creator=self.user,
            status=3,
        )
        ProductionTask.objects.create(
            plan=plan,
            name="装配任务",
            code="TASK-BI",
            procedure=procedure,
            quantity=100,
            completed_quantity=80,
            qualified_quantity=76,
            defective_quantity=4,
            plan_start_time=now,
            plan_end_time=now + timedelta(days=2),
            actual_start_time=now,
            assignee=self.user,
            creator=self.user,
            status=2,
        )
        request = self.factory.get(
            "/dashboard/production/",
            {
                "start_date": now.date().isoformat(),
                "end_date": now.date().isoformat(),
                "department": str(self.department.pk),
            },
        )
        request.user = self.user

        metrics = build_production_metrics(
            self.user,
            resolve_dashboard_filters(request),
        )

        self.assertEqual(metrics["production_efficiency"], 80.0)
        self.assertEqual(metrics["pass_rate"], 95.0)
        self.assertEqual(metrics["scrap_rate"], 5.0)
        self.assertIsNone(metrics["rework_rate"])


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "dashboard-presentation-tests",
        }
    },
    SESSION_ENGINE="django.contrib.sessions.backends.db",
    STORAGES={
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    },
)
class DashboardPresentationTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="dashboard-presentation",
            password="test-pass-123",
            is_superuser=True,
        )
        self.client.force_login(self.user)

    def test_overview_filter_changes_all_summary_data(self):
        included = Customer.objects.create(name="筛选范围客户")
        excluded = Customer.objects.create(name="范围外客户")
        Customer.objects.filter(pk=included.pk).update(
            create_time=datetime(2026, 7, 10),
        )
        Customer.objects.filter(pk=excluded.pk).update(
            create_time=datetime(2026, 8, 10),
        )
        included_order = CustomerOrder.objects.create(
            customer=included,
            order_number="BI-FILTER-IN",
            product_name="范围内订单",
            amount=100,
            order_date=datetime(2026, 7, 10).date(),
            status="completed",
            create_user=self.user,
        )
        CustomerOrder.objects.filter(pk=included_order.pk).update(
            create_time=datetime(2026, 7, 10),
        )
        excluded_order = CustomerOrder.objects.create(
            customer=excluded,
            order_number="BI-FILTER-OUT",
            product_name="范围外订单",
            amount=900,
            order_date=datetime(2026, 8, 10).date(),
            status="completed",
            create_user=self.user,
        )
        CustomerOrder.objects.filter(pk=excluded_order.pk).update(
            create_time=datetime(2026, 8, 10),
        )

        response = self.client.get(
            reverse("home:dashboard"),
            {"start_date": "2026-07-01", "end_date": "2026-07-31"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["system_stats"]["total_customers"], 1)
        self.assertEqual(response.context["system_stats"]["total_orders"], 1)
        self.assertEqual(len(response.context["recent_transactions"]), 1)

    def test_empty_business_database_invalidates_dashboard_caches(self):
        request = RequestFactory().get(
            "/dashboard/",
            {"start_date": "2026-07-01", "end_date": "2026-07-31"},
        )
        request.user = self.user
        filters = resolve_dashboard_filters(request)
        old_database_key = _dashboard_cache_key(
            self.user,
            filters,
            {
                "ENGINE": "django.db.backends.mysql",
                "NAME": "previous_erp",
                "HOST": "shared-redis-old-database",
                "PORT": "3306",
                "USER": "erp",
            },
        )
        cache.set(
            f"{old_database_key}_summary",
            {
                "system_stats": {
                    "total_customers": 16,
                    "total_orders": 17,
                    "month_sales_amount": 259,
                },
                "system_stat_cards": [],
            },
            60,
        )
        current_key = _dashboard_cache_key(self.user, filters)
        cache.set(
            f"{current_key}_summary",
            {
                "system_stats": {
                    "total_customers": 16,
                    "total_orders": 17,
                    "month_sales_amount": 259,
                },
                "system_stat_cards": [],
            },
            60,
        )
        cache.set(
            current_key,
            {
                "todo_count": 9,
                "approval_count": 8,
                "message_count": 7,
                "approval_processing": 6,
                "completed_task_count": 5,
                "system_stats": {"total_customers": 16},
                "pie_data": [],
                "trend_data": {},
                "recent_approvals": [],
                "pending_tasks": [],
                "login_admin": self.user,
            },
            60,
        )

        response = self.client.get(
            reverse("home:dashboard"),
            {"start_date": "2026-07-01", "end_date": "2026-07-31"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["system_stats"]["total_customers"], 0)
        self.assertEqual(response.context["system_stats"]["total_orders"], 0)
        self.assertEqual(response.context["system_stats"]["month_sales_amount"], 0)
        self.assertFalse(response.context["business_data_available"])
        self.assertEqual(response.context["system_stat_cards"], [])
        self.assertIsNone(cache.get(current_key))
        self.assertIsNone(cache.get(f"{current_key}_summary"))

    def test_all_screens_use_shared_bi_shell_filters_and_empty_state(self):
        for route_name in (
            "home:dashboard",
            "home:finance_dashboard",
            "home:business_dashboard",
            "home:production_dashboard",
        ):
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "css/bi-dashboard.css")
                self.assertContains(response, "data-bi-shell")
                self.assertContains(response, "data-bi-filter")
                self.assertNotContains(response, "data-empty-state")
                self.assertNotContains(response, "bi-global-empty")

    def test_dashboard_switches_all_four_screens_without_page_navigation(self):
        response = self.client.get(reverse("home:dashboard"))
        content = response.content.decode()

        self.assertIn("activateDashboard", content)
        self.assertNotIn("window.location.href = tab.href", content)
        self.assertEqual(content.count("data-dashboard-panel="), 4)
        self.assertContains(response, 'data-bi-fullscreen aria-label="全屏展示"', count=1)
        self.assertContains(response, 'id="salesTrendChart"', count=1)

    def test_unavailable_screen_cannot_be_loaded_from_a_saved_tab(self):
        self.user.is_superuser = False
        self.user.save(update_fields=["is_superuser"])
        response = self.client.get(reverse("home:dashboard"), {"screen": "finance"})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-dashboard-panel="finance"')
        self.assertNotContains(response, 'data-dashboard-target="finance"')
