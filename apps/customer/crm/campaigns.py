from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone

from apps.crm.models import (
    CRMEvent,
    CRMAuditLog,
    CampaignMember,
    ContactChannelPreference,
    MarketingCampaign,
)
from apps.customer.crm.permissions import customer_scope
from apps.customer.models import Contact


def create_campaign(*, name, channel, content_template, objective='', owner=None,
                    created_by=None, audience_filter=None, status='draft'):
    if channel not in dict(MarketingCampaign.CHANNEL_CHOICES):
        raise ValidationError('营销渠道无效')
    if status not in dict(MarketingCampaign.STATUS_CHOICES):
        raise ValidationError('营销活动状态无效')
    campaign = MarketingCampaign.objects.create(
        name=str(name or '').strip(),
        objective=str(objective or '').strip(),
        channel=channel,
        status=status,
        content_template=str(content_template or '').strip(),
        audience_filter=dict(audience_filter or {}),
        owner=owner,
        created_by=created_by,
    )
    if not campaign.name or not campaign.content_template:
        campaign.delete()
        raise ValidationError('活动名称和内容模板不能为空')
    return campaign


def set_contact_preference(*, contact, channel, status, actor=None, reason=''):
    if channel not in dict(MarketingCampaign.CHANNEL_CHOICES):
        raise ValidationError('联系人偏好渠道无效')
    if status not in dict(ContactChannelPreference.STATUS_CHOICES):
        raise ValidationError('联系人偏好状态无效')
    return ContactChannelPreference.objects.create(
        contact=contact, channel=channel, status=status,
        changed_by=actor, reason=str(reason or '').strip(),
    )


def build_campaign_audience(*, campaign, actor=None):
    if not campaign.owner_id:
        raise ValidationError('营销活动必须配置负责人后才能构建受众')
    customers = customer_scope(campaign.owner)
    filter_spec = campaign.audience_filter or {}
    if filter_spec.get('industry_id'):
        customers = customers.filter(industry_id=filter_spec['industry_id'])
    if filter_spec.get('province'):
        customers = customers.filter(province=filter_spec['province'])
    customers = list(customers.prefetch_related(
        Prefetch('contacts', queryset=Contact.objects.order_by('-is_primary', 'id'),
                 to_attr='campaign_contacts')
    ).order_by('id'))

    contact_ids = [contact.id for customer in customers for contact in customer.campaign_contacts]
    existing_members = {
        member.contact_id: member
        for member in CampaignMember.active.filter(
            campaign=campaign, contact_id__in=contact_ids
        )
    } if contact_ids else {}
    latest_preferences = {}
    if contact_ids:
        for preference in ContactChannelPreference.objects.filter(
                contact_id__in=contact_ids, channel=campaign.channel
        ).order_by('contact_id', '-changed_at', '-id'):
            latest_preferences.setdefault(preference.contact_id, preference)

    members_by_contact = dict(existing_members)
    new_members = []
    with transaction.atomic():
        for customer in customers:
            for contact in customer.campaign_contacts:
                member = existing_members.get(contact.id)
                if member:
                    continue
                preference = latest_preferences.get(contact.id)
                suppressed = preference and preference.status in ('opted_out', 'blocked')
                member = CampaignMember(
                    campaign=campaign, customer=customer, contact=contact,
                    status='suppressed' if suppressed else 'pending',
                    suppression_reason=preference.reason if suppressed else '',
                )
                new_members.append(member)
        if new_members:
            CampaignMember.objects.bulk_create(new_members, batch_size=500)
            members_by_contact.update({member.contact_id: member for member in new_members})
        members = [members_by_contact[contact.id]
                   for customer in customers for contact in customer.campaign_contacts]
        CRMAuditLog.objects.create(
            actor=actor, object_type='crm.marketing_campaign',
            object_id=str(campaign.id), action='campaign_audience_built',
            after_data={
                'member_count': len(members),
                'suppressed_count': sum(item.status == 'suppressed' for item in members),
            }, source='crm.marketing',
        )
    return members


def queue_campaign_delivery(*, campaign, actor=None):
    if campaign.status != 'active':
        raise ValidationError('只有进行中的营销活动可以投递')
    queued = []
    with transaction.atomic():
        members = CampaignMember.active.select_for_update().filter(
            campaign=campaign, status='pending'
        ).select_related('contact').order_by('id')
        for member in members:
            target = member.contact.email if campaign.channel == 'email' else member.contact.phone
            if not target:
                member.status = 'suppressed'
                member.suppression_reason = '联系人缺少渠道地址'
                member.save(update_fields=['status', 'suppression_reason', 'updated_at'])
                continue
            member.status = 'queued'
            member.queued_at = timezone.now()
            member.save(update_fields=['status', 'queued_at', 'updated_at'])
            CRMEvent.objects.create(
                event_type='marketing_campaign.delivery_requested',
                aggregate_type='crm.campaign_member', aggregate_id=str(member.id),
                idempotency_key=f'marketing_campaign.delivery_requested:{member.id}',
                payload={
                    'campaign_id': campaign.id, 'member_id': member.id,
                    'channel': campaign.channel, 'target': target,
                    'content': campaign.content_template,
                },
            )
            queued.append(member)
        if queued:
            CRMAuditLog.objects.create(
                actor=actor, object_type='crm.marketing_campaign',
                object_id=str(campaign.id), action='campaign_delivery_queued',
                after_data={'queued_member_ids': [item.id for item in queued]},
                source='crm.marketing',
            )
    return queued
