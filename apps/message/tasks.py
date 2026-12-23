"""
生日祝福定时任务。

通过 Celery beat 或管理命令 `send_birthday_greetings` 触发。
幂等：同一天同一用户已有记录则跳过。
"""
import logging

from django.utils import timezone

logger = logging.getLogger(__name__)

try:
    from celery import shared_task
except ImportError:  # pragma: no cover — celery optional at dev-time
    def shared_task(func=None, **kwargs):
        if func is None:
            return lambda f: f
        return func


BIRTHDAY_CATEGORY_CODE = 'birthday_greeting'
BIRTHDAY_RELATED_TYPE = 'birthday_greeting'


def _run_send_birthday_greetings():
    """Core logic — reusable from both the Celery task and the management command."""
    from apps.user.models import Admin
    from apps.user.utils.date_utils import legacy_date_to_date
    from apps.message.models import Message
    from apps.message.services import MessageService

    today = timezone.localdate()
    sent = skipped = errors = 0

    category = MessageService.get_or_create_category(
        code=BIRTHDAY_CATEGORY_CODE,
        name='生日祝福',
        category_type='system',
    )

    qs = Admin.objects.filter(status=1).exclude(birthday=0)
    for user in qs.iterator(chunk_size=200):
        try:
            birth = legacy_date_to_date(user.birthday)
            if not birth:
                continue
            if (birth.month, birth.day) != (today.month, today.day):
                continue
            # 幂等检查：今天已发过则跳过
            already = Message.objects.filter(
                user=user,
                related_object_type=BIRTHDAY_RELATED_TYPE,
                related_object_id=user.pk,
                created_at__date=today,
            ).exists()
            if already:
                skipped += 1
                continue
            display_name = getattr(user, 'name', '') or user.username or str(user.pk)
            Message.objects.create(
                category=category,
                user=user,
                sender=None,
                title=f'生日快乐，{display_name}！',
                content=(
                    f'亲爱的 {display_name}，今天是您的生日，'
                    '祝您生日快乐、工作顺心！'
                ),
                priority=2,
                is_broadcast=False,
                related_object_type=BIRTHDAY_RELATED_TYPE,
                related_object_id=user.pk,
                action_url='',
            )
            sent += 1
        except Exception:
            errors += 1
            logger.exception('发送生日祝福失败: user_id=%s', user.pk)

    logger.info(
        '生日祝福任务完成: date=%s sent=%d skipped=%d errors=%d',
        today.isoformat(), sent, skipped, errors,
    )
    return {'date': today.isoformat(), 'sent': sent, 'skipped': skipped, 'errors': errors}


@shared_task(name='apps.message.tasks.send_birthday_greetings')
def send_birthday_greetings():
    """Celery task: 每日发送当天生日员工的站内祝福消息。"""
    return _run_send_birthday_greetings()
