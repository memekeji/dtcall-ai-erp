import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from apps.payroll.models import PayrollPeriod, Payslip
from apps.payroll.views import PayrollPeriodListView, PayslipListView


class PayrollDataScopeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.employee = User.objects.create_user(username='payroll-self', status=1)
        self.other = User.objects.create_user(username='payroll-other', status=1)
        self.period = PayrollPeriod.objects.create(name='2026-12', year=2026, month=12)
        self.own = Payslip.objects.create(
            period=self.period, employee=self.employee, status=Payslip.STATUS_CONFIRMED,
        )
        self.other_slip = Payslip.objects.create(
            period=self.period, employee=self.other, status=Payslip.STATUS_CONFIRMED,
        )

    def test_payroll_view_permission_only_returns_own_confirmed_slips(self):
        request = RequestFactory().get(
            '/payroll/payslips/', HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        request.user = self.employee
        with patch.object(self.employee, 'has_perm', side_effect=lambda code: code == 'user.view_payroll'):
            response = PayslipListView.as_view()(request)
            periods = PayrollPeriodListView.as_view()(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual([row['id'] for row in payload['data']], [self.own.pk])
        self.assertNotEqual(self.own.pk, self.other_slip.pk)
        self.assertEqual(periods.status_code, 403)

    def test_payroll_manager_can_view_all_slips(self):
        request = RequestFactory().get(
            '/payroll/payslips/', HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        request.user = self.employee
        with patch.object(self.employee, 'has_perm', side_effect=lambda code: code == 'user.manage_payroll'):
            response = PayslipListView.as_view()(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual({row['id'] for row in payload['data']}, {self.own.pk, self.other_slip.pk})
