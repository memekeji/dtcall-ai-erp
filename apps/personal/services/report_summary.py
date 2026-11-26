from django.utils import timezone

from apps.ai.models import AITask
from apps.ai.utils.ai_client import AIClient


def generate_report_summary(report, user):
    if not report.is_visible_to(user):
        raise PermissionError('无权生成或查看该工作汇报总结')
    task = AITask.objects.create(
        user=user,
        task_type='document_summary',
        task_params={'report_id': report.pk, 'source': 'work_report'},
        status='running',
        started_at=timezone.now(),
    )
    try:
        messages = [{
            'role': 'user',
            'content': (
                '请对以下工作汇报生成简洁、客观的管理摘要，包含完成事项、问题风险和下一步计划。\n'
                f'标题：{report.title}\n总结：{report.summary}\n已完成：{report.completed_work}\n'
                f'问题：{report.problems}\n下一步：{report.next_work}'
            ),
        }]
        summary = str(AIClient().chat_completion(messages=messages, temperature=0.2)).strip()
        if not summary:
            raise ValueError('AI 未返回有效总结')
        report.ai_summary = summary
        report.ai_summary_task = task
        report.save(update_fields=['ai_summary', 'ai_summary_task', 'updated_at'])
        task.status = 'completed'
        task.result = {'summary': summary, 'report_id': report.pk}
        task.completed_at = timezone.now()
        task.save(update_fields=['status', 'result', 'completed_at'])
        return task
    except Exception as exc:
        task.status = 'failed'
        task.error_message = str(exc)[:2000]
        task.completed_at = timezone.now()
        task.save(update_fields=['status', 'error_message', 'completed_at'])
        raise
