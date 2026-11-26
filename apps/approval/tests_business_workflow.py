from datetime import date

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.approval.models import Approval
from apps.contract.models import Contract, ContractCate, Purchase
from apps.finance.models import Expense
from apps.user.models import Admin


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class BusinessApprovalWorkflowTests(TestCase):
    def setUp(self):
        self.applicant = Admin.objects.create_user(
            username='biz-applicant', password='test-pass', is_superuser=True)
        self.reviewer = Admin.objects.create_user(
            username='biz-reviewer', password='test-pass', is_superuser=True)
        self.outsider = Admin.objects.create_user(
            username='biz-outsider', password='test-pass', is_superuser=True)
        self.category = ContractCate.objects.create(title='业务审批测试')

    def _login(self, user):
        self.client.force_login(user, backend='apps.user.auth_backend.AdminAuthBackend')
        session = self.client.session
        session['admin_id'] = user.pk
        session['admin_name'] = user.name or user.username
        session['admin_username'] = user.username
        session.save()

    def _set_reviewer(self, business_key):
        from apps.approval.services.default_flows import ensure_default_flows

        flow = ensure_default_flows()[business_key]
        step = flow.steps.order_by('step_order').first()
        step.step_type = 'specific_user'
        step.approver = self.reviewer
        step.approver_role = ''
        step.save(update_fields=['step_type', 'approver', 'approver_role'])
        return flow

    def test_sales_contract_submission_and_approval_sync_business_status(self):
        from apps.approval.services.business_approval import process_business_approval, submit_business_record

        self._set_reviewer('sales_contract')
        contract = Contract.objects.create(
            code='HT-BIZ-001', name='销售合同审批测试', customer='客户A',
            cost='1200.00', admin_id=self.applicant.pk,
        )

        approval = submit_business_record(contract, 'sales_contract', self.applicant)
        repeated = submit_business_record(contract, 'sales_contract', self.applicant)

        contract.refresh_from_db()
        self.assertEqual(approval.pk, repeated.pk)
        self.assertEqual(contract.approval_id, approval.pk)
        self.assertEqual(contract.check_status, 1)
        self.assertTrue(approval.tasks.filter(handler=self.reviewer, status='pending').exists())

        with self.assertRaisesMessage(PermissionError, '待处理审批任务'):
            process_business_approval(approval, self.outsider, 'approve')

        process_business_approval(approval, self.reviewer, 'approve', '合同条款无异议')
        contract.refresh_from_db()
        approval.refresh_from_db()
        self.assertEqual(approval.status, 2)
        self.assertEqual(contract.check_status, 2)

    def test_purchase_contract_rejection_syncs_business_status(self):
        from apps.approval.services.business_approval import process_business_approval, submit_business_record

        self._set_reviewer('purchase_contract')
        purchase = Purchase.objects.create(
            name='采购合同审批测试', code='CG-BIZ-001', cate=self.category,
            amount='800.00', sign_time=date.today(), start_time=date.today(),
            end_time=date.today(), admin=self.applicant,
        )

        approval = submit_business_record(purchase, 'purchase_contract', self.applicant)
        process_business_approval(approval, self.reviewer, 'reject', '供应商条款需调整')

        purchase.refresh_from_db()
        approval.refresh_from_db()
        self.assertEqual(approval.status, 3)
        self.assertEqual(purchase.check_status, 3)

    def test_reimbursement_submission_and_approval_sync_business_status(self):
        from apps.approval.services.business_approval import process_business_approval, submit_business_record

        self._set_reviewer('reimbursement')
        expense = Expense.objects.create(
            code='BX-BIZ-001', admin_id=self.applicant.pk, cost='99.00',
            create_time=1,
        )

        approval = submit_business_record(expense, 'reimbursement', self.applicant)
        process_business_approval(approval, self.reviewer, 'approve', '票据齐全')

        expense.refresh_from_db()
        approval.refresh_from_db()
        self.assertEqual(approval.status, 2)
        self.assertEqual(expense.check_status, 2)
        self.assertEqual(expense.approval_id, approval.pk)

    def test_business_record_ids_for_scope_use_approval_relations(self):
        from apps.approval.services.business_approval import business_record_ids_for_scope, submit_business_record

        self._set_reviewer('sales_contract')
        contract = Contract.objects.create(
            code='HT-BIZ-QUEUE', name='队列范围测试', customer='客户B',
            cost='500.00', admin_id=self.applicant.pk,
        )
        submit_business_record(contract, 'sales_contract', self.applicant, cc_user_ids=[self.outsider.pk])

        self.assertIn(contract.pk, business_record_ids_for_scope(self.applicant, 'sales_contract', 'submitted'))
        self.assertIn(contract.pk, business_record_ids_for_scope(self.reviewer, 'sales_contract', 'pending'))
        self.assertIn(contract.pk, business_record_ids_for_scope(self.outsider, 'sales_contract', 'cc'))

    def test_sales_contract_action_endpoint_and_pending_tab_use_real_tasks(self):
        self._set_reviewer('sales_contract')
        contract = Contract.objects.create(
            code='HT-BIZ-API', name='接口审批测试', customer='客户C',
            cost='600.00', admin_id=self.applicant.pk,
        )
        self._login(self.applicant)

        submit = self.client.post(
            reverse('contract:contract_sales_approval_action'),
            data={'id': contract.pk, 'action': 'submit'},
            content_type='application/json',
        )
        self.assertEqual(submit.status_code, 200)
        self.assertEqual(submit.json()['code'], 0)

        self._login(self.outsider)
        denied = self.client.post(
            reverse('contract:contract_sales_approval_action'),
            data={'id': contract.pk, 'action': 'approve'},
            content_type='application/json',
        )
        self.assertEqual(denied.status_code, 400)

        self._login(self.reviewer)
        pending = self.client.get(reverse('contract:contract_sales_datalist'), {'tab': '2'})
        self.assertEqual([row['id'] for row in pending.json()['data']], [contract.pk])
        approved = self.client.post(
            reverse('contract:contract_sales_approval_action'),
            data={'id': contract.pk, 'action': 'approve', 'comment': '通过'},
            content_type='application/json',
        )
        self.assertEqual(approved.status_code, 200)

        contract.refresh_from_db()
        self.assertEqual(contract.check_status, 2)

    def test_reimbursement_http_flow_uses_approval_task_permissions(self):
        self._set_reviewer('reimbursement')
        expense = Expense.objects.create(
            code='BX-BIZ-API', admin_id=self.applicant.pk, cost='199.00', create_time=2,
        )
        self._login(self.applicant)
        submitted = self.client.post(
            reverse('finance:reimbursement_submit'),
            data={'expense_id': expense.pk},
            content_type='application/json',
        )
        self.assertEqual(submitted.status_code, 200)

        self._login(self.reviewer)
        pending = self.client.get(reverse('finance:reimbursement_datalist'), {'tab': '2'})
        self.assertEqual([row['id'] for row in pending.json()['data']], [expense.pk])
        approved = self.client.post(
            reverse('finance:reimbursement_approve'),
            data={'expense_id': expense.pk, 'action': 'approved', 'notes': '票据齐全'},
            content_type='application/json',
        )
        self.assertEqual(approved.status_code, 200)

        expense.refresh_from_db()
        self.assertEqual(expense.check_status, 2)

    def test_reimbursement_batch_approval_rejects_users_without_pending_tasks(self):
        from apps.approval.services.business_approval import submit_business_record

        self._set_reviewer('reimbursement')
        expense = Expense.objects.create(
            code='BX-BIZ-BATCH', admin_id=self.applicant.pk, cost='299.00', create_time=3,
        )
        submit_business_record(expense, 'reimbursement', self.applicant)
        self._login(self.outsider)

        response = self.client.post(
            reverse('finance:reimbursement_batch_approve'),
            data={'ids': [expense.pk], 'action': 'approve'},
            content_type='application/json',
        )

        expense.refresh_from_db()
        self.assertEqual(response.json()['code'], 1)
        self.assertEqual(expense.check_status, 1)
