"""
OA 审批创建钩子：在 ApprovalRequest 创建后尝试同步创建统一审批引擎记录。
失败仅记录日志，不影响原审批流程。
"""
import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)


@receiver(post_save, sender='oa.ApprovalRequest')
def link_unified_approval(sender, instance, created, update_fields, **kwargs):
    """ApprovalRequest 创建时同步创建统一 Approval 并回填 unified_approval。

    update_fields 包含 'unified_approval' 时跳过，避免保存回填时递归触发。
    已有 unified_approval 时也跳过（幂等）。
    """
    if update_fields is not None and 'unified_approval' in update_fields:
        return
    if not created:
        return
    if getattr(instance, 'unified_approval_id', None):
        return
    try:
        from apps.approval.services.business_approval import submit_business_record
        approval = submit_business_record(
            instance,
            'oa_request',
            instance.applicant,
        )
        # 回填 unified_approval，使用 update_fields 以防止递归
        type(instance).objects.filter(pk=instance.pk).update(unified_approval=approval)
        instance.unified_approval_id = approval.pk
    except Exception:
        logger.exception(
            'OA 统一审批创建失败: oa_approval_request_id=%s', instance.pk,
        )
