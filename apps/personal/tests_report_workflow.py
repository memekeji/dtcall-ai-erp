from datetime import date
from unittest.mock import patch

from django.test import TestCase

from apps.ai.models import AITask
from apps.personal.models import WorkReport
from apps.user.models import Admin


class WorkReportWorkflowTests(TestCase):
    def setUp(self):
        self.author = Admin.objects.create_user(username='report-author', password='test-pass')
        self.reviewer = Admin.objects.create_user(username='report-reviewer', password='test-pass')
        self.cc_user = Admin.objects.create_user(username='report-cc', password='test-pass')
        self.outsider = Admin.objects.create_user(username='report-outsider', password='test-pass')
        self.report = WorkReport.objects.create(
            title='本周交付汇报', report_type='weekly', report_date=date.today(),
            summary='完成核心模块开发', completed_work='完成审批接入',
            next_work='推进采集闭环', user=self.author,
        )

    def test_submission_creates_approval_tasks_and_cc_visibility(self):
        from apps.personal.services.report_workflow import submit_report

        approval = submit_report(
            self.report,
            self.author,
            reviewer_ids=[self.reviewer.pk],
            cc_user_ids=[self.cc_user.pk],
        )

        self.report.refresh_from_db()
        self.assertTrue(self.report.is_submitted)
        self.assertEqual(self.report.approval_id, approval.pk)
        self.assertTrue(approval.tasks.filter(handler=self.reviewer, status='pending').exists())
        self.assertEqual(approval.cc_user_ids, [self.cc_user.pk])
        self.assertTrue(self.report.is_visible_to(self.reviewer))
        self.assertTrue(self.report.is_visible_to(self.cc_user))
        self.assertFalse(self.report.is_visible_to(self.outsider))

    def test_submission_requires_at_least_one_reviewer(self):
        from apps.personal.services.report_workflow import submit_report

        with self.assertRaisesMessage(ValueError, '提交对象'):
            submit_report(self.report, self.author, reviewer_ids=[])

    @patch('apps.personal.services.report_summary.AIClient')
    def test_ai_summary_uses_real_task_record_and_persists_result(self, client_class):
        from apps.personal.services.report_summary import generate_report_summary

        client_class.return_value.chat_completion.return_value = '本周完成审批接入，下周推进采集闭环。'

        task = generate_report_summary(self.report, self.author)

        self.report.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(task.task_type, 'document_summary')
        self.assertEqual(task.status, 'completed')
        self.assertEqual(self.report.ai_summary, '本周完成审批接入，下周推进采集闭环。')
        self.assertEqual(self.report.ai_summary_task_id, task.pk)

    @patch('apps.personal.services.report_summary.AIClient')
    def test_ai_summary_failure_is_auditable(self, client_class):
        from apps.personal.services.report_summary import generate_report_summary

        client_class.return_value.chat_completion.side_effect = RuntimeError('模型不可用')

        with self.assertRaisesMessage(RuntimeError, '模型不可用'):
            generate_report_summary(self.report, self.author)

        task = AITask.objects.get(task_params__report_id=self.report.pk)
        self.assertEqual(task.status, 'failed')
        self.assertIn('模型不可用', task.error_message)
