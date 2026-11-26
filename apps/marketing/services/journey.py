from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.marketing.models import (
    AudienceSnapshot,
    MarketingCampaign,
    OutreachTask,
)


def _database_datetime(value):
    if not settings.USE_TZ and timezone.is_aware(value):
        return timezone.make_naive(value, timezone.get_default_timezone())
    return value


@transaction.atomic
def materialize_campaign_tasks(campaign, *, now=None):
    now = _database_datetime(now or timezone.now())
    if campaign.status not in {
        MarketingCampaign.Status.APPROVED,
        MarketingCampaign.Status.RUNNING,
    }:
        raise ValidationError({"campaign": "只有已审批或运行中的活动可以创建触达任务。"})
    snapshot = campaign.audience_snapshots.filter(
        status=AudienceSnapshot.Status.FROZEN,
    ).order_by("-version").first()
    if snapshot is None:
        raise ValidationError({"audience": "活动没有已冻结受众。"})
    steps = list(campaign.journey_steps.filter(is_active=True).order_by("position", "pk"))
    created = 0
    for member in snapshot.members.select_related("contact", "customer"):
        for step in steps:
            if step.channel != member.channel:
                continue
            key = f"campaign:{campaign.pk}:snapshot:{snapshot.pk}:member:{member.pk}:step:{step.key}"
            _, was_created = OutreachTask.objects.get_or_create(
                idempotency_key=key,
                defaults={
                    "campaign": campaign,
                    "audience_member": member,
                    "journey_step": step,
                    "due_at": now + timedelta(minutes=step.delay_minutes),
                },
            )
            created += int(was_created)
    return created


@transaction.atomic
def start_campaign(campaign, *, now=None):
    if campaign.status == MarketingCampaign.Status.APPROVED:
        campaign.transition_to(MarketingCampaign.Status.RUNNING)
    elif campaign.status != MarketingCampaign.Status.RUNNING:
        raise ValidationError({"status": "活动必须先完成审批。"})
    return materialize_campaign_tasks(campaign, now=now)


def campaign_metrics(campaign):
    statuses = Counter(campaign.outreach_tasks.values_list("status", flat=True))
    attempts_total = campaign.outreach_tasks.filter(
        delivery_attempts__isnull=False,
    ).values("delivery_attempts__id").count()
    total = sum(statuses.values())
    accepted = sum(statuses[status] for status in (
        OutreachTask.Status.ACCEPTED,
        OutreachTask.Status.DELIVERED,
        OutreachTask.Status.REPLIED,
        OutreachTask.Status.BOUNCED,
    ))
    delivered = sum(statuses[status] for status in (
        OutreachTask.Status.DELIVERED,
        OutreachTask.Status.REPLIED,
    ))
    return {
        "tasks_total": total,
        "attempts_total": attempts_total,
        "scheduled": statuses[OutreachTask.Status.SCHEDULED],
        "sending": statuses[OutreachTask.Status.SENDING],
        "accepted": statuses[OutreachTask.Status.ACCEPTED],
        "delivered": statuses[OutreachTask.Status.DELIVERED],
        "replied": statuses[OutreachTask.Status.REPLIED],
        "bounced": statuses[OutreachTask.Status.BOUNCED],
        "failed": statuses[OutreachTask.Status.FAILED],
        "suppressed": statuses[OutreachTask.Status.SUPPRESSED],
        "acceptance_rate": accepted / total if total else 0.0,
        "delivery_rate": delivered / total if total else 0.0,
    }


__all__ = ["campaign_metrics", "materialize_campaign_tasks", "start_campaign"]
