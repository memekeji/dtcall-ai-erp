from django.core.exceptions import ValidationError
from django.db import transaction

from apps.customer.models import Contact
from apps.marketing.models import (
    AudienceMember,
    AudienceSnapshot,
    MarketingCampaign,
    MarketingJourneyStep,
)
from apps.spider.models import EnterpriseProfile


CHANNEL_DESTINATION_FIELDS = {
    MarketingJourneyStep.Channel.EMAIL: "email",
    MarketingJourneyStep.Channel.SMS: "phone",
    MarketingJourneyStep.Channel.SIP: "phone",
}


def _criteria(campaign, criteria):
    value = criteria if criteria is not None else campaign.target_definition
    if not isinstance(value, dict):
        raise ValidationError({"target_definition": "目标定义必须是对象。"})
    return value


def _eligible_profiles(criteria):
    queryset = EnterpriseProfile.objects.filter(
        customer__isnull=False,
        customer__belong_uid=0,
        customer__discard_time=0,
        customer__delete_time=0,
        marketing_eligible=True,
    ).select_related("customer")
    customer_ids = criteria.get("customer_ids") or []
    if customer_ids:
        queryset = queryset.filter(customer_id__in=customer_ids)
    industries = criteria.get("industries") or []
    if industries:
        queryset = queryset.filter(industry_name__in=industries)
    return queryset.order_by("pk")


def _next_snapshot_version(campaign):
    latest = campaign.audience_snapshots.order_by("-version").values_list(
        "version",
        flat=True,
    ).first()
    return (latest or 0) + 1


@transaction.atomic
def build_audience_snapshot(campaign, *, actor, criteria=None):
    if actor is None:
        raise ValidationError({"frozen_by": "创建受众快照必须记录操作人。"})
    if campaign.status in {
        MarketingCampaign.Status.APPROVED,
        MarketingCampaign.Status.RUNNING,
        MarketingCampaign.Status.PAUSED,
        MarketingCampaign.Status.COMPLETED,
        MarketingCampaign.Status.CANCELLED,
    }:
        raise ValidationError({"campaign": "运行中的活动不能重新构建受众。"})

    selection = _criteria(campaign, criteria)
    channels = tuple(
        dict.fromkeys(
            str(channel).strip().lower()
            for channel in (
                selection.get("channels")
                or [MarketingJourneyStep.Channel.EMAIL]
            )
            if str(channel).strip()
        )
    )
    valid_channels = set(MarketingJourneyStep.Channel.values)
    if not channels or any(channel not in valid_channels for channel in channels):
        raise ValidationError({"channels": "受众渠道配置无效。"})

    snapshot = AudienceSnapshot.objects.create(
        campaign=campaign,
        version=_next_snapshot_version(campaign),
        selection_criteria=selection,
    )
    for profile in _eligible_profiles(selection):
        contacts = Contact.objects.filter(
            customer=profile.customer,
            source_verification_status="verified",
        ).exclude(source_url="").exclude(public_purpose="").order_by("pk")
        for contact in contacts:
            for channel in channels:
                destination_field = CHANNEL_DESTINATION_FIELDS.get(channel)
                if destination_field is None:
                    continue
                destination = getattr(contact, destination_field, "") or ""
                if not str(destination).strip():
                    continue
                AudienceMember.objects.create(
                    snapshot=snapshot,
                    customer=profile.customer,
                    contact=contact,
                    channel=channel,
                    destination=destination,
                    qualification_evidence={
                        "profile_id": profile.pk,
                        "marketing_eligible": profile.marketing_eligible,
                        "completeness": str(profile.completeness),
                        "confidence": str(profile.confidence),
                        "source_verification_status": contact.source_verification_status,
                        "source_url": contact.source_url,
                    },
                )

    snapshot.freeze(actor=actor)
    return snapshot


__all__ = ["build_audience_snapshot"]
