"""Mobile-first sales activity services with durable source evidence."""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.crm.models import CRMAuditLog, MobileActivityEvidence, SalesActivity

from .events import publish_event


def _decimal(value, field_name):
    try:
        result = Decimal(str(value))
        if not result.is_finite():
            raise ValueError
        return result
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({field_name: '必须是有效数字'}) from exc


def _saved_actor(actor):
    if not getattr(actor, 'pk', None):
        raise ValidationError('操作人必须是已保存的用户')
    return actor


def check_in_visit(*, customer, actor, latitude, longitude, accuracy_meters,
                   address, device_recorded_at=None, notes=''):
    """Record a visit and its immutable, device-originated check-in evidence."""
    actor = _saved_actor(actor)
    latitude = _decimal(latitude, 'latitude')
    longitude = _decimal(longitude, 'longitude')
    accuracy_meters = _decimal(accuracy_meters, 'accuracy_meters')
    if not -90 <= latitude <= 90:
        raise ValidationError({'latitude': '必须在 -90 到 90 之间'})
    if not -180 <= longitude <= 180:
        raise ValidationError({'longitude': '必须在 -180 到 180 之间'})
    if accuracy_meters < 0:
        raise ValidationError({'accuracy_meters': '不能为负数'})
    address = str(address or '').strip()
    if not address:
        raise ValidationError({'address': '不能为空'})
    device_recorded_at = device_recorded_at or timezone.now()

    with transaction.atomic():
        activity = SalesActivity.objects.create(
            activity_type='visit', subject=f'拜访：{customer.name}'[:255],
            content=str(notes or '').strip(), occurred_at=device_recorded_at,
            owner=actor, customer=customer, created_by=actor,
        )
        evidence = MobileActivityEvidence.objects.create(
            activity=activity, evidence_type='checkin', latitude=latitude,
            longitude=longitude, accuracy_meters=accuracy_meters, address=address,
            device_recorded_at=device_recorded_at, created_by=actor,
        )
        publish_event(
            event_type='sales_activity.visit_checked_in',
            aggregate_type='crm.sales_activity', aggregate_id=str(activity.id),
            idempotency_key=f'sales_activity.visit_checked_in:{activity.id}',
            payload={
                'activity_id': activity.id, 'customer_id': customer.id,
                'evidence_id': evidence.id, 'latitude': str(latitude),
                'longitude': str(longitude), 'accuracy_meters': str(accuracy_meters),
            },
        )
        CRMAuditLog.objects.create(
            actor=actor, object_type='crm.mobile_activity_evidence',
            object_id=str(evidence.id), action='visit_checked_in',
            after_data={'activity_id': activity.id, 'customer_id': customer.id, 'address': address},
            source='crm.mobile_activity',
        )
    return activity, evidence


def add_voice_transcript(*, activity, actor, provider, provider_reference,
                         transcript, confidence):
    """Store unmodified private ASR output against an existing activity."""
    actor = _saved_actor(actor)
    if not getattr(activity, 'pk', None):
        raise ValidationError('销售活动必须已保存')
    provider = str(provider or '').strip()
    provider_reference = str(provider_reference or '').strip()
    transcript = str(transcript or '').strip()
    confidence = _decimal(confidence, 'confidence')
    if not provider or not provider_reference or not transcript:
        raise ValidationError('提供方、提供方记录ID和转写内容不能为空')
    if not 0 <= confidence <= 1:
        raise ValidationError({'confidence': '必须在 0 到 1 之间'})

    with transaction.atomic():
        evidence = MobileActivityEvidence.objects.create(
            activity=activity, evidence_type='voice_transcript', provider=provider,
            provider_reference=provider_reference, raw_transcript=transcript,
            confidence=confidence, created_by=actor,
        )
        publish_event(
            event_type='sales_activity.voice_transcript_added',
            aggregate_type='crm.sales_activity', aggregate_id=str(activity.id),
            idempotency_key=f'sales_activity.voice_transcript_added:{evidence.id}',
            payload={'activity_id': activity.id, 'evidence_id': evidence.id, 'provider': provider},
        )
        CRMAuditLog.objects.create(
            actor=actor, object_type='crm.mobile_activity_evidence',
            object_id=str(evidence.id), action='voice_transcript_added',
            after_data={'activity_id': activity.id, 'provider': provider, 'provider_reference': provider_reference},
            source='crm.mobile_activity',
        )
    return evidence


def confirm_transcript(*, evidence, actor, revised_text):
    """Attach a human-reviewed transcript without changing the ASR source text."""
    actor = _saved_actor(actor)
    revised_text = str(revised_text or '').strip()
    if not revised_text:
        raise ValidationError({'revised_text': '不能为空'})
    with transaction.atomic():
        locked = MobileActivityEvidence.objects.select_for_update().get(pk=evidence.pk)
        if locked.evidence_type != 'voice_transcript':
            raise ValidationError('只有语音转写证据可以人工确认')
        if locked.is_human_confirmed:
            raise ValidationError('语音转写已经人工确认，禁止覆盖历史确认结果')
        locked.confirmed_transcript = revised_text
        locked.is_human_confirmed = True
        locked.confirmed_by = actor
        locked.confirmed_at = timezone.now()
        locked.save(update_fields=[
            'confirmed_transcript', 'is_human_confirmed', 'confirmed_by', 'confirmed_at',
        ])
        publish_event(
            event_type='sales_activity.voice_transcript_confirmed',
            aggregate_type='crm.sales_activity', aggregate_id=str(locked.activity_id),
            idempotency_key=f'sales_activity.voice_transcript_confirmed:{locked.id}:{locked.confirmed_at.isoformat()}',
            payload={'activity_id': locked.activity_id, 'evidence_id': locked.id, 'confirmed_by': actor.id},
        )
        CRMAuditLog.objects.create(
            actor=actor, object_type='crm.mobile_activity_evidence',
            object_id=str(locked.id), action='voice_transcript_confirmed',
            before_data={'is_human_confirmed': False},
            after_data={'is_human_confirmed': True, 'confirmed_transcript': revised_text},
            source='crm.mobile_activity',
        )
    return locked
