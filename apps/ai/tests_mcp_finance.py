import importlib
import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase

from apps.ai.services import mcp_finance
from apps.finance.models import Expense
from apps.finance.views import ExpenseUpdateView
from apps.user.models import Admin


class FinanceCatalogTests(SimpleTestCase):
    def test_catalog_import_does_not_query_choices_or_form_initializers(self):
        importlib.reload(mcp_finance)
        operation = next(item for item in mcp_finance.OPERATIONS if item['name'] == 'finance_expense_create')
        self.assertEqual(operation['schema']['properties']['cost']['type'], 'number')
        self.assertNotIn('enum', operation['schema']['properties']['project_id'])
        self.assertTrue(all(item['encoding'] in {'form', 'json'} for item in mcp_finance.OPERATIONS))
        self.assertEqual(len(mcp_finance.OPERATIONS), len({item['name'] for item in mcp_finance.OPERATIONS}))


class NativeFinanceMCPTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = Admin.objects.create_superuser(username='finance-native-super', password='test-password')
        self.other = Admin.objects.create_user(username='finance-native-other', password='test-password')
        self.factory = RequestFactory()

    @staticmethod
    def expense_data(**changes):
        return {'code': 'MCP-EXPENSE-001', 'subject_id': 0, 'project_id': 0,
                'cost': 12.50, 'income_month': 202611, 'file_ids': '[]', 'remark': '原生创建', **changes}

    def test_native_create_preview_never_writes_then_confirmed_execution_creates(self):
        from apps.ai.services.native_mcp import native_mcp_registry

        args = {'data': self.expense_data()}
        preview = native_mcp_registry.prepare(self.user, 'finance_expense_create', args)
        self.assertTrue(preview['requires_confirmation'])
        self.assertFalse(Expense.objects.exists())
        result = native_mcp_registry.execute(self.user, 'finance_expense_create', args)
        self.assertTrue(result['success'], result)
        expense = Expense.objects.get()
        self.assertEqual(expense.cost, Decimal('12.50'))
        self.assertEqual(expense.admin_id, self.user.pk)

    def test_native_update_uses_original_controller_and_current_scope(self):
        from apps.ai.services.native_mcp import native_mcp_registry

        expense = Expense.objects.create(admin_id=self.user.pk, code='MCP-BEFORE', cost=5)
        args = {'path': {'pk': expense.pk}, 'data': self.expense_data(code='MCP-AFTER', cost=22.50)}
        preview = native_mcp_registry.prepare(self.user, 'finance_expense_update', args)
        expense.refresh_from_db()
        self.assertEqual(expense.cost, Decimal('5'))
        self.assertEqual(preview['change_set'][0]['object_pk'], str(expense.pk))
        result = native_mcp_registry.execute(self.user, 'finance_expense_update', args)
        self.assertTrue(result['success'], result)
        expense.refresh_from_db()
        self.assertEqual(expense.cost, Decimal('22.50'))

    def test_out_of_scope_target_is_denied_before_preview_and_native_update(self):
        from django.http import Http404
        from apps.ai.services.native_mcp import native_mcp_registry

        user = Admin.objects.create_user(username='finance-scoped-editor', password='test-password')
        user.user_permissions.add(Permission.objects.get(content_type__app_label='finance', codename='change_expense'))
        expense = Expense.objects.create(admin_id=self.other.pk, code='PRIVATE', cost=7)
        args = {'path': {'pk': expense.pk}, 'data': self.expense_data()}
        with patch.object(native_mcp_registry, '_check_native_middleware'):
            with self.assertRaises(Expense.DoesNotExist):
                native_mcp_registry.prepare(user, 'finance_expense_update', args)
        request = self.factory.post('/finance/expense/edit/', self.expense_data())
        request.user = user
        with self.assertRaises(Http404):
            ExpenseUpdateView.as_view()(request, pk=expense.pk)
        expense.refresh_from_db()
        self.assertEqual(expense.cost, Decimal('7'))

    def test_native_expense_delete_rejects_approved_record(self):
        from apps.ai.services.native_mcp import native_mcp_registry

        expense = Expense.objects.create(admin_id=self.user.pk, code='APPROVED', cost=7, check_status=2)
        result = native_mcp_registry.execute(self.user, 'finance_expense_delete', {'data': {'id': expense.pk}})
        self.assertFalse(result['success'])
        self.assertTrue(Expense.objects.filter(pk=expense.pk).exists())

    def test_partial_update_preview_preserves_existing_form_fields(self):
        from apps.ai.services.native_mcp import native_mcp_registry

        expense = Expense.objects.create(admin_id=self.user.pk, code='PARTIAL', cost=7, file_ids='[]', remark='保留')
        preview = native_mcp_registry.prepare(self.user, 'finance_expense_update', {
            'path': {'pk': expense.pk}, 'data': {'cost': 18.75},
        })
        result = native_mcp_registry.execute(self.user, 'finance_expense_update', preview['action_plan']['changes'])
        self.assertTrue(result['success'], result)
        expense.refresh_from_db()
        self.assertEqual(expense.cost, Decimal('18.75'))
        self.assertEqual(expense.code, 'PARTIAL')
        self.assertEqual(expense.remark, '保留')

    def test_ajax_business_form_error_preserves_non_field_error(self):
        expense = Expense.objects.create(admin_id=self.user.pk, code='LOCKED', cost=7, check_status=2)
        request = self.factory.post('/finance/expense/edit/', self.expense_data(),
                                    HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = self.user
        response = ExpenseUpdateView.as_view()(request, pk=expense.pk)
        self.assertEqual(response.status_code, 400)
        self.assertIn('仅草稿', json.loads(response.content)['errors']['__all__'][0])
        expense.refresh_from_db()
        self.assertEqual(expense.cost, Decimal('7'))

    def test_assigned_approver_can_preview_and_list_but_cannot_edit_other_owner(self):
        from apps.ai.services.native_mcp import native_mcp_registry
        from apps.approval.models import Approval, ApprovalFlow, ApprovalStep, ApprovalTask
        from apps.finance.views import ExpenseListView

        approver = Admin.objects.create_user(username='finance-approver', password='test-password')
        approver.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='finance', codename__in=['view_expense', 'approve_expense', 'change_expense']))
        expense = Expense.objects.create(admin_id=self.other.pk, code='ASSIGNED', cost=7, check_status=1)
        flow = ApprovalFlow.objects.create(name='跨部门报销审批', code='finance-native-approval')
        step = ApprovalStep.objects.create(flow=flow, step_name='审批', step_order=1, approver=approver)
        approval = Approval.objects.create(title='跨部门报销', flow=flow, business_type='reimbursement',
                                           business_id=expense.pk, applicant_id=self.other.pk, status=1)
        expense.approval = approval
        expense.save(update_fields=['approval'])
        ApprovalTask.objects.create(approval=approval, step=step, handler=approver)
        with patch.object(native_mcp_registry, '_check_native_middleware'):
            preview = native_mcp_registry.prepare(approver, 'finance_expense_approve', {
                'data': {'expense_id': expense.pk, 'action': 'approved'},
            })
            self.assertTrue(preview['requires_confirmation'])
            with self.assertRaises(Expense.DoesNotExist):
                native_mcp_registry.prepare(approver, 'finance_expense_update', {
                    'path': {'pk': expense.pk}, 'data': {'cost': 99},
                })
        request = self.factory.get('/finance/expense/datalist/', {'tab': '2'})
        request.user = approver
        response = ExpenseListView.as_view()(request)
        self.assertEqual([item['id'] for item in json.loads(response.content)['data']], [expense.pk])

    def test_dashboard_statistics_does_not_include_another_owners_expenses(self):
        from django.utils import timezone
        from apps.finance.views import FinanceStatisticsView

        user = Admin.objects.create_user(username='finance-statistics-reader', password='test-password')
        user.user_permissions.add(Permission.objects.get(content_type__app_label='finance', codename='view_statistics'))
        now = int(timezone.now().timestamp())
        Expense.objects.create(admin_id=user.pk, code='VISIBLE', cost=11, expense_time=now)
        Expense.objects.create(admin_id=self.other.pk, code='HIDDEN', cost=500, expense_time=now)
        request = self.factory.get('/finance/statistics/')
        request.user = user
        response = FinanceStatisticsView.as_view()(request)
        data = json.loads(response.content)
        self.assertEqual(data['code'], 0, data)
        self.assertEqual(data['data']['expense_stats']['total_amount'], 11)
        self.assertEqual(data['data']['pending']['expenses'], 1)
