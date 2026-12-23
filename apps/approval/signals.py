import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)


def _approval_model():
    from apps.approval.models import Approval
    return Approval


def _get_sync_fn():
    from apps.approval.services.business_approval import sync_business_record
    return sync_business_record


@receiver(post_save, sender='approval.Approval')
def sync_approval_business_record(sender, instance, **kwargs):
    """当 Approval.status 变化时幂等同步关联业务单据的遗留字段。

    任何直接修改 Approval 状态的路径（如管理后台或脚本）都会触发
    此信号，从而保证 check_status 等遗留字段与主表同步，避免审批
    绕过问题。
    """
    update_fields = kwargs.get('update_fields')
    # 若明确指定了更新字段但不含 status / current_step_order，跳过
    if update_fields is not None and not (
        'status' in update_fields or 'current_step_order' in update_fields
    ):
        return
    try:
        sync_fn = _get_sync_fn()
        sync_fn(instance)
    except Exception:
        logger.exception(
            '自动同步审批业务单据旧字段失败: approval_id=%s business_type=%s',
            instance.pk,
            getattr(instance, 'business_type', ''),
        )
