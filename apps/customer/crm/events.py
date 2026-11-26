from copy import deepcopy
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.crm.models import CRMEvent


class EventIdempotencyConflict(RuntimeError):
    """The same idempotency key was reused for a different event."""


def _event_identity(event):
    return (
        event.event_type,
        event.aggregate_type,
        event.aggregate_id,
        event.payload,
    )


def publish_event(
    *, event_type, aggregate_type, aggregate_id, payload, idempotency_key,
    available_at=None,
):
    if not all((event_type, aggregate_type, str(aggregate_id), idempotency_key)):
        raise ValueError('事件类型、聚合对象和幂等键不能为空')
    if not isinstance(payload or {}, dict):
        raise ValueError('事件载荷必须是结构化对象')
    values = {
        'event_type': str(event_type),
        'aggregate_type': str(aggregate_type),
        'aggregate_id': str(aggregate_id),
        'payload': deepcopy(payload or {}),
    }
    defaults = dict(values)
    defaults['available_at'] = available_at or timezone.now()
    try:
        with transaction.atomic():
            event, created = CRMEvent.objects.get_or_create(
                idempotency_key=str(idempotency_key), defaults=defaults
            )
    except IntegrityError:
        event = CRMEvent.objects.get(idempotency_key=str(idempotency_key))
        created = False
    if not created and _event_identity(event) != (
        values['event_type'], values['aggregate_type'], values['aggregate_id'], values['payload']
    ):
        raise EventIdempotencyConflict('CRM事件幂等键已被不同事件占用')
    return event


def replay_event(event_id, *, replay_key):
    if not str(replay_key).strip():
        raise ValueError('回放键不能为空')
    original = CRMEvent.objects.get(pk=event_id)
    payload = deepcopy(original.payload or {})
    metadata = dict(payload.get('_meta') or {})
    metadata.update({'replay_of': original.id, 'automation_depth': 0})
    payload['_meta'] = metadata
    return publish_event(
        event_type=original.event_type,
        aggregate_type=original.aggregate_type,
        aggregate_id=original.aggregate_id,
        payload=payload,
        idempotency_key=f'{original.idempotency_key}:replay:{replay_key}',
    )


def claim_pending_events(
    *, limit, worker_id, retry_failed=False, now=None, max_attempts=5,
    lock_timeout=timedelta(minutes=15),
):
    now = now or timezone.now()
    statuses = ['pending']
    if retry_failed:
        statuses.append('failed')
    with transaction.atomic():
        exhausted = list(CRMEvent.objects.select_for_update(skip_locked=True).filter(
            status='processing',
            locked_at__lte=now - lock_timeout,
            attempts__gte=max_attempts,
        ).order_by('id'))
        for event in exhausted:
            event.status = 'dead'
            event.locked_at = None
            event.locked_by = ''
            event.last_error = '处理租约过期且已达到最大尝试次数'
            event.save(update_fields=['status', 'locked_at', 'locked_by', 'last_error'])
        claimable = Q(status__in=statuses) | Q(
            status='processing', locked_at__lte=now - lock_timeout
        )
        queryset = CRMEvent.objects.select_for_update(skip_locked=True).filter(
            claimable,
            available_at__lte=now,
            attempts__lt=max_attempts,
        ).order_by('available_at', 'id')
        events = list(queryset[:max(0, int(limit))])
        for event in events:
            event.status = 'processing'
            event.attempts += 1
            event.locked_at = now
            event.locked_by = str(worker_id)[:100]
            event.last_error = ''
            event.save(update_fields=[
                'status', 'attempts', 'locked_at', 'locked_by', 'last_error'
            ])
    return events


def preview_pending_events(*, limit, retry_failed=False, now=None, max_attempts=5):
    now = now or timezone.now()
    statuses = ['pending']
    if retry_failed:
        statuses.append('failed')
    return list(CRMEvent.objects.filter(
        status__in=statuses,
        available_at__lte=now,
        attempts__lt=max_attempts,
    ).order_by('available_at', 'id')[:max(0, int(limit))])
