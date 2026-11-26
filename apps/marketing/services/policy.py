from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone as datetime_timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from apps.marketing.models import (
    MarketingCampaign,
    MarketingJourneyStep,
    OutreachTask,
    SuppressionEntry,
)


CONFIRMED_TASK_STATUSES = {
    OutreachTask.Status.ACCEPTED,
    OutreachTask.Status.DELIVERED,
    OutreachTask.Status.REPLIED,
    OutreachTask.Status.BOUNCED,
}


@dataclass(frozen=True)
class SendPolicyDecision:
    allowed: bool
    code: str = "allowed"
    message: str = ""
    retry_at: object = None


def _destination_type(channel):
    if channel == MarketingJourneyStep.Channel.EMAIL:
        return SuppressionEntry.IdentifierType.EMAIL
    if channel in {
        MarketingJourneyStep.Channel.SMS,
        MarketingJourneyStep.Channel.SIP,
    }:
        return SuppressionEntry.IdentifierType.PHONE
    return SuppressionEntry.IdentifierType.WECOM


def _local_time(value, campaign):
    try:
        zone = ZoneInfo(campaign.timezone_name)
    except Exception:
        zone = ZoneInfo("Asia/Shanghai")
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.get_default_timezone())
    return value.astimezone(zone), zone


def _database_time(value):
    if not settings.USE_TZ and timezone.is_aware(value):
        return timezone.make_naive(value, timezone.get_default_timezone())
    return value


def _next_quiet_end(local_now, campaign, end_time, zone):
    end_date = local_now.date()
    if campaign.quiet_hours_start and campaign.quiet_hours_end:
        if campaign.quiet_hours_start > campaign.quiet_hours_end:
            if local_now.timetz().replace(tzinfo=None) >= campaign.quiet_hours_start:
                end_date += timedelta(days=1)
    naive = datetime.combine(end_date, end_time)
    return _database_time(
        timezone.make_aware(naive, timezone=zone).astimezone(datetime_timezone.utc)
    )


def _quiet_hours_decision(task, at):
    campaign = task.campaign
    start = campaign.quiet_hours_start
    end = campaign.quiet_hours_end
    if start is None or end is None or start == end:
        return None
    local_now, zone = _local_time(at, campaign)
    local_clock = local_now.timetz().replace(tzinfo=None)
    active = (
        start <= local_clock < end
        if start < end
        else local_clock >= start or local_clock < end
    )
    if not active:
        return None
    return SendPolicyDecision(
        False,
        "quiet_hours",
        "当前处于活动静默时段。",
        _next_quiet_end(local_now, campaign, end, zone),
    )


def _frequency_decision(task, at):
    campaign = task.campaign
    members = task.audience_member.__class__.objects.filter(
        destination_hash=task.audience_member.destination_hash,
    )
    confirmed = OutreachTask.objects.filter(
        audience_member__in=members,
        status__in=CONFIRMED_TASK_STATUSES,
    ).exclude(pk=task.pk)
    total_count = confirmed.count()
    if campaign.total_frequency_limit and total_count >= campaign.total_frequency_limit:
        return SendPolicyDecision(False, "total_frequency_limit", "已达到联系人总触达上限。")

    local_now, zone = _local_time(at, campaign)
    day_start = timezone.make_aware(
        datetime.combine(local_now.date(), time.min),
        timezone=zone,
    ).astimezone(datetime_timezone.utc)
    day_start = _database_time(day_start)
    daily_count = confirmed.filter(updated_at__gte=day_start).count()
    if campaign.daily_frequency_limit and daily_count >= campaign.daily_frequency_limit:
        next_day = timezone.make_aware(
            datetime.combine(local_now.date() + timedelta(days=1), time.min),
            timezone=zone,
        ).astimezone(datetime_timezone.utc)
        next_day = _database_time(next_day)
        return SendPolicyDecision(
            False,
            "daily_frequency_limit",
            "已达到联系人每日触达上限。",
            next_day,
        )
    return None


def evaluate_send_policy(task, *, at=None):
    at = at or timezone.now()
    database_at = _database_time(at)
    campaign = task.campaign
    if campaign.status != MarketingCampaign.Status.RUNNING:
        return SendPolicyDecision(False, "campaign_not_running", "活动当前不可发送。")

    channel = task.journey_step.channel
    identifier_type = _destination_type(channel)
    suppression = SuppressionEntry.effective_for(
        identifier=task.audience_member.destination,
        identifier_type=identifier_type,
        channel=channel,
        campaign=campaign,
        at=database_at,
    )
    if suppression is not None:
        return SendPolicyDecision(False, "suppressed", "联系人命中抑制名单。")

    quiet = _quiet_hours_decision(task, at)
    if quiet is not None:
        return quiet
    frequency = _frequency_decision(task, at)
    if frequency is not None:
        return frequency
    return SendPolicyDecision(True)


def _cancel_future_tasks(task):
    return OutreachTask.objects.filter(
        campaign=task.campaign,
        audience_member=task.audience_member,
        status__in=(OutreachTask.Status.SCHEDULED, OutreachTask.Status.SENDING),
    ).exclude(pk=task.pk).update(
        status=OutreachTask.Status.CANCELLED,
        lease_owner="",
        lease_expires_at=None,
        updated_at=timezone.now(),
    )


def _create_suppression(task, *, reason, source_reference):
    identifier_type = _destination_type(task.journey_step.channel)
    existing = SuppressionEntry.effective_for(
        identifier=task.audience_member.destination,
        identifier_type=identifier_type,
        channel=task.journey_step.channel,
        campaign=task.campaign,
    )
    if existing is not None:
        if (
            SuppressionEntry.REASON_PRIORITIES[reason]
            > existing.reason_priority
        ):
            existing.reason = reason
            existing.reason_priority = SuppressionEntry.REASON_PRIORITIES[reason]
            existing.source_reference = source_reference
            existing.save(update_fields={
                "reason",
                "reason_priority",
                "source_reference",
                "updated_at",
            })
        return existing
    return SuppressionEntry.create_for(
        identifier=task.audience_member.destination,
        identifier_type=identifier_type,
        reason=reason,
        source_reference=source_reference,
    )


def record_positive_reply(task, *, source_reference):
    suppression = _create_suppression(
        task,
        reason=SuppressionEntry.Reason.POSITIVE_REPLY,
        source_reference=source_reference,
    )
    _cancel_future_tasks(task)
    return suppression


def record_unsubscribe(task, *, source_reference):
    suppression = _create_suppression(
        task,
        reason=SuppressionEntry.Reason.UNSUBSCRIBE,
        source_reference=source_reference,
    )
    _cancel_future_tasks(task)
    return suppression


def enforce_campaign_guardrails(campaign):
    if campaign.status != MarketingCampaign.Status.RUNNING:
        return None
    policy = campaign.policy if isinstance(campaign.policy, dict) else {}
    accepted_count = campaign.outreach_tasks.filter(
        status__in=CONFIRMED_TASK_STATUSES,
    ).count()
    try:
        cost_per_send = Decimal(str(policy.get("cost_per_send", "0")))
    except (InvalidOperation, TypeError, ValueError):
        cost_per_send = Decimal("0")
    if campaign.budget_amount > 0 and cost_per_send > 0:
        if cost_per_send * accepted_count >= campaign.budget_amount:
            campaign.transition_to(MarketingCampaign.Status.PAUSED, actor=campaign.owner)
            return "budget_exhausted"

    complaint_count = SuppressionEntry.objects.filter(
        campaign=campaign,
        reason=SuppressionEntry.Reason.COMPLAINT,
        is_active=True,
    ).count()
    try:
        complaint_limit = float(policy.get("complaint_rate_limit", 1))
        complaint_min = int(policy.get("complaint_min_sends", 10))
    except (TypeError, ValueError):
        complaint_limit, complaint_min = 1, 10
    if accepted_count >= complaint_min and accepted_count:
        if complaint_count / accepted_count >= complaint_limit:
            campaign.transition_to(MarketingCampaign.Status.PAUSED, actor=campaign.owner)
            return "complaint_rate_exceeded"
    return None


__all__ = [
    "SendPolicyDecision",
    "enforce_campaign_guardrails",
    "evaluate_send_policy",
    "record_positive_reply",
    "record_unsubscribe",
]
