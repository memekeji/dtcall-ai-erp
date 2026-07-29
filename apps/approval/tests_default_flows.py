from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.approval.models import Approval, ApprovalFlow, ApprovalRecord, ApprovalTask
from apps.user.models import Admin


class DefaultApprovalFlowTests(TestCase):
    def setUp(self):
        self.admin = Admin.objects.create_superuser(
            username='approval-default-admin', password='test-pass', email='admin@example.com'
        )

    def test_initializer_creates_all_protected_business_flows_idempotently(self):
        from apps.approval.services.default_flows import DEFAULT_FLOW_DEFINITIONS, ensure_default_flows

        first = ensure_default_flows()
        second = ensure_default_flows()

        self.assertEqual(len(first), len(DEFAULT_FLOW_DEFINITIONS))
        self.assertEqual(len(second), len(DEFAULT_FLOW_DEFINITIONS))
        self.assertEqual(
            ApprovalFlow.objects.filter(business_key__in=DEFAULT_FLOW_DEFINITIONS).count(),
            len(DEFAULT_FLOW_DEFINITIONS),
        )
        for business_key, definition in DEFAULT_FLOW_DEFINITIONS.items():
            flow = ApprovalFlow.objects.get(business_key=business_key)
            self.assertTrue(flow.is_system_default)
            self.assertTrue(flow.is_delete_protected)
            self.assertEqual(flow.name, definition['name'])
            self.assertGreater(flow.steps.count(), 0)

    def test_protected_flow_cannot_be_deleted_but_steps_remain_editable(self):
        from apps.approval.services.default_flows import ensure_default_flows

        flow = ensure_default_flows()['sales_contract']
        step = flow.steps.order_by('step_order').first()
        step.step_name = '销售负责人复核'
        step.save(update_fields=['step_name'])

        with self.assertRaisesMessage(ValidationError, '系统默认审批流程不能删除'):
            flow.delete()

        step.refresh_from_db()
        self.assertEqual(step.step_name, '销售负责人复核')

    def test_delete_endpoint_rejects_protected_flow(self):
        from apps.approval.services.default_flows import ensure_default_flows

        flow = ensure_default_flows()['purchase_contract']
        self.client.force_login(self.admin)

        response = self.client.post(reverse(
            'approval:delete_item', kwargs={'model_name': 'approvalflow', 'pk': flow.pk}
        ))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])
        self.assertTrue(ApprovalFlow.objects.filter(pk=flow.pk).exists())


class BusinessApprovalQueueTests(TestCase):
    def setUp(self):
        from apps.approval.services.default_flows import ensure_default_flows

        self.applicant = Admin.objects.create_user(username='approval-applicant', password='test-pass')
        self.reviewer = Admin.objects.create_user(username='approval-reviewer', password='test-pass')
        self.cc_user = Admin.objects.create_user(username='approval-cc', password='test-pass')
        self.flow = ensure_default_flows()['sales_contract']
        self.step = self.flow.steps.order_by('step_order').first()
        self.approval = Approval.objects.create(
            title='销售合同审批',
            flow=self.flow,
            applicant_id=self.applicant.pk,
            status=1,
            business_type='sales_contract',
            business_id=88,
            cc_user_ids=[self.cc_user.pk],
        )
        self.task = ApprovalTask.objects.create(
            approval=self.approval, step=self.step, handler=self.reviewer
        )

    def test_queue_scopes_are_backed_by_real_approval_relations(self):
        from apps.approval.services.business_approval import approvals_for_scope

        self.assertTrue(approvals_for_scope(self.applicant, 'submitted').filter(pk=self.approval.pk).exists())
        self.assertTrue(approvals_for_scope(self.reviewer, 'pending').filter(pk=self.approval.pk).exists())
        self.assertTrue(approvals_for_scope(self.cc_user, 'cc').filter(pk=self.approval.pk).exists())

        self.task.status = 'completed'
        self.task.result = 'approve'
        self.task.save(update_fields=['status', 'result'])
        ApprovalRecord.objects.create(
            approval=self.approval,
            step_order=self.step.step_order,
            step_name=self.step.step_name,
            action='approve',
            handler=self.reviewer,
        )

        self.assertTrue(approvals_for_scope(self.reviewer, 'reviewed').filter(pk=self.approval.pk).exists())


class DefaultFlowFallbackHandlerTests(TestCase):
    def test_department_head_step_falls_back_to_active_superuser(self):
        from apps.approval.services.business_approval import submit_business_record
        from apps.contract.models import Contract

        applicant = Admin.objects.create_user(username='fallback-applicant', password='test-pass')
        fallback_admin = Admin.objects.create_superuser(
            username='fallback-admin', password='test-pass', email='fallback@example.com')
        contract = Contract.objects.create(
            code='HT-FALLBACK-001', name='默认审批兜底', admin_id=applicant.pk)

        approval = submit_business_record(contract, 'sales_contract', applicant)

        self.assertTrue(approval.tasks.filter(
            status='pending', handler=fallback_admin).exists())
