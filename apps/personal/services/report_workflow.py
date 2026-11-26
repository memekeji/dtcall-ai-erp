from django.db import transaction
from django.utils import timezone

from apps.approval.models import Approval, ApprovalRecord, ApprovalTask
from apps.approval.services.default_flows import ensure_default_flows
from apps.user.models import Admin


@transaction.atomic
def submit_report(report, author, *, reviewer_ids, cc_user_ids=None):
    reviewers = list(Admin.objects.filter(
        pk__in=list(dict.fromkeys(reviewer_ids or [])), status=1).order_by('pk'))
    if not reviewers:
        raise ValueError('请至少选择一个提交对象')
    cc_users = list(Admin.objects.filter(
        pk__in=list(dict.fromkeys(cc_user_ids or [])), status=1).order_by('pk'))
    flow = ensure_default_flows()['work_report']
    step = flow.steps.order_by('step_order').first()
    if not step:
        raise ValueError('工作汇报审批流程没有可用节点')
    approval, _ = Approval.objects.get_or_create(
        business_type='work_report', business_id=report.pk,
        defaults={
            'title': f'工作汇报：{report.title}', 'flow': flow,
            'applicant_id': author.pk, 'status': 1,
        })
    approval.flow = flow
    approval.applicant_id = author.pk
    approval.status = 1
    approval.current_step_order = step.step_order
    approval.cc_user_ids = [user.pk for user in cc_users]
    approval.save(update_fields=[
        'flow', 'applicant_id', 'status', 'current_step_order', 'cc_user_ids', 'update_time'])
    approval.tasks.filter(status='pending').update(
        status='cancelled', result='resubmit', completed_at=timezone.now())
    ApprovalTask.objects.bulk_create([
        ApprovalTask(approval=approval, step=step, handler=reviewer)
        for reviewer in reviewers
    ])
    ApprovalRecord.objects.create(
        approval=approval, step_order=0, step_name='提交工作汇报',
        action='submit', handler=author)
    report.approval = approval
    report.is_submitted = True
    report.submitted_at = timezone.now()
    report.save(update_fields=['approval', 'is_submitted', 'submitted_at', 'updated_at'])
    report.recipient_users.set(reviewers)
    report.cc_users.set(cc_users)
    return approval
