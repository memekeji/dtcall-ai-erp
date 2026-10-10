from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import DecimalField, F, Sum
from django.utils import timezone

from apps.crm.models import (
    CRMEvent,
    CRMAuditLog,
    CustomerHealthSnapshot,
    RenewalPlan,
    SalesActivity,
    SalesTask,
)
from apps.customer.models import CustomerContract, CustomerOrder, CustomerOrderReminder
from apps.finance.models import AccountsReceivable


User = get_user_model()


def _health_level(score):
    if score >= 80:
        return 'healthy'
    if score >= 70:
        return 'attention'
    if score >= 50:
        return 'risk'
    return 'critical'


def _day_start(value):
    result = datetime.combine(value, time.min)
    if timezone.is_aware(timezone.now()):
        return timezone.make_aware(result, timezone.get_current_timezone())
    return result


def _local_date(value=None):
    value = value or timezone.now()
    return timezone.localdate(value) if timezone.is_aware(value) else value.date()


def snapshot_customer_health(customer, *, as_of=None, actor=None):
    """Create one evidence-linked health snapshot per customer and day."""
    as_of = as_of or _local_date()
    existing = CustomerHealthSnapshot.objects.filter(
        customer=customer, snapshot_date=as_of
    ).first()
    if existing:
        return existing

    recent_since = _day_start(as_of - timedelta(days=30))
    recent_activity_count = SalesActivity.active.filter(
        customer=customer, occurred_at__gte=recent_since
    ).count()
    completed_delivery_count = CustomerOrder.objects.filter(
        customer=customer, delete_time=0, status__in=('delivered', 'completed')
    ).count()
    overdue_receivables = AccountsReceivable.objects.filter(
        customer_id=customer.id,
        status__in=('overdue', 'bad_debt'),
    )
    overdue_amount = overdue_receivables.aggregate(
        total=Sum(
            F('amount') - F('received_amount'),
            output_field=DecimalField(max_digits=15, decimal_places=2),
        )
    )['total'] or Decimal('0.00')
    overdue_task_count = SalesTask.active.filter(
        customer=customer,
        status__in=('pending', 'in_progress'),
        due_at__lt=_day_start(as_of + timedelta(days=1)),
    ).count()

    factors = {
        'base': 70,
        'recent_activity': 10 if recent_activity_count else 0,
        'completed_delivery': 10 if completed_delivery_count else 0,
        'overdue_receivable': -25 if overdue_amount > 0 else 0,
        'overdue_task': -15 if overdue_task_count else 0,
    }
    score = max(0, min(100, sum(factors.values())))
    facts = {
        'as_of': as_of.isoformat(),
        'recent_activity_count': recent_activity_count,
        'completed_delivery_count': completed_delivery_count,
        'overdue_receivable_count': overdue_receivables.count(),
        'overdue_receivable_amount': f'{overdue_amount:.2f}',
        'overdue_task_count': overdue_task_count,
    }
    with transaction.atomic():
        snapshot, _ = CustomerHealthSnapshot.objects.get_or_create(
            customer=customer,
            snapshot_date=as_of,
            defaults={
                'score': score,
                'level': _health_level(score),
                'factors': factors,
                'facts': facts,
                'created_by': actor,
            },
        )
    return snapshot


def _contract_owner(contract):
    if contract.customer.principal_id:
        return contract.customer.principal
    if contract.customer.belong_uid:
        return User.objects.filter(pk=contract.customer.belong_uid).first()
    return None


def _claim_order_reminder(order, trigger, channel, scheduled_date, *, as_of):
    with transaction.atomic():
        reminder, _ = CustomerOrderReminder.objects.select_for_update().get_or_create(
            order=order,
            trigger=trigger,
            channel=channel,
            scheduled_date=scheduled_date,
        )
        if reminder.status in ('accepted', 'suppressed'):
            return None
        if reminder.last_attempt_at and _local_date(reminder.last_attempt_at) >= as_of:
            return None
        reminder.status = 'processing'
        reminder.attempt_count += 1
        reminder.last_attempt_at = timezone.now()
        reminder.error = ''
        reminder.save(update_fields=[
            'status', 'attempt_count', 'last_attempt_at', 'error', 'update_time',
        ])
        return reminder


def _finish_order_reminder(reminder, status, *, provider_message_id='', error=''):
    reminder.status = status
    reminder.provider_message_id = str(provider_message_id or '')
    reminder.error = str(error or '')[:2000]
    reminder.sent_at = timezone.now() if status == 'accepted' else None
    reminder.save(update_fields=[
        'status', 'provider_message_id', 'error', 'sent_at', 'update_time',
    ])


def _send_employee_order_reminder(order, reminder, trigger):
    from apps.message.services import MessageService

    owner = _contract_owner(order)
    if owner is None:
        _finish_order_reminder(reminder, 'failed', error='客户尚未分配归属员工')
        return 'failed'
    expired = trigger == 'expired'
    title = f'订单已到期：{order.order_number}' if expired else f'订单即将到期：{order.order_number}'
    content = (
        f'客户 {order.customer.name} 的订单 {order.order_number} '
        f'{"已于" if expired else "将于"} {order.expiry_date:%Y-%m-%d} 到期，请及时跟进。'
    )
    try:
        message = MessageService.send_notification(
            title=title,
            content=content,
            category_code='task',
            user_ids=[owner.id],
            priority=3 if expired else 2,
            related_object_type='customer_order',
            related_object_id=order.id,
            action_url=f'/customer/orders/{order.id}/detail/',
        )
    except Exception:
        _finish_order_reminder(reminder, 'failed', error='站内消息创建失败')
        return 'failed'
    if message is None:
        _finish_order_reminder(reminder, 'suppressed', error='归属员工已关闭任务通知')
        return 'suppressed'
    _finish_order_reminder(reminder, 'accepted', provider_message_id=f'message:{message.id}')
    return 'accepted'


def _send_customer_order_reminder(order, reminder, channel):
    from apps.crm.models import ContactChannelPreference
    from apps.marketing.channels import SendRequest, channel_registry
    from apps.marketing.channels.base import ChannelError
    from apps.marketing.models import ChannelCredential

    target_field = 'email' if channel == 'email' else 'phone'
    contact = order.customer.contacts.exclude(**{target_field: ''}).order_by('-is_primary', 'id').first()
    if contact is None:
        _finish_order_reminder(reminder, 'suppressed', error=f'客户联系人缺少{target_field}')
        return 'suppressed'
    preference = ContactChannelPreference.objects.filter(
        contact=contact, channel=channel
    ).first()
    if preference and preference.status in ('opted_out', 'blocked'):
        _finish_order_reminder(reminder, 'suppressed', error=preference.reason or '客户已退订该渠道')
        return 'suppressed'
    credential = ChannelCredential.objects.filter(
        channel=channel,
        status=ChannelCredential.Status.LIVE_VERIFIED,
    ).order_by('id').first()
    if credential is None:
        _finish_order_reminder(reminder, 'failed', error='没有已真实验证的渠道凭证')
        return 'failed'
    content = (
        f'尊敬的{contact.contact_person or order.customer.name}，您的订单 '
        f'{order.order_number} 将于 {order.expiry_date:%Y-%m-%d} 到期，请联系专属服务人员处理后续事项。'
    )
    try:
        adapter = channel_registry.build(credential.provider, credential=credential)
        result = adapter.send(SendRequest(
            recipient=str(getattr(contact, target_field) or '').strip(),
            idempotency_key=(
                f'customer-order:{order.id}:pre-expiry:{channel}:'
                f'{reminder.scheduled_date.isoformat()}'
            ),
            subject=f'订单 {order.order_number} 到期提醒',
            text_body=content,
            metadata={'order_id': order.id, 'customer_id': order.customer_id},
        ))
    except (ChannelError, LookupError, ValueError) as exc:
        _finish_order_reminder(reminder, 'failed', error=str(exc))
        return 'failed'
    except Exception:
        _finish_order_reminder(reminder, 'failed', error='渠道投递异常，请检查渠道配置')
        return 'failed'
    if result.status.value not in ('accepted', 'delivered', 'replied'):
        _finish_order_reminder(reminder, 'failed', error='渠道未确认接收提醒')
        return 'failed'
    _finish_order_reminder(
        reminder,
        'accepted',
        provider_message_id=result.provider_message_id,
    )
    return 'accepted'


def process_order_expiry_reminders(*, as_of=None, limit=100):
    """投递到期提醒；返回本批次结果统计，重复执行不会重复发送。"""
    as_of = as_of or _local_date()
    result = {'attempted': 0, 'accepted': 0, 'suppressed': 0, 'failed': 0}
    base = CustomerOrder.objects.filter(
        delete_time=0,
        customer__delete_time=0,
        expiry_date__isnull=False,
    ).exclude(status__in=('completed', 'cancelled')).select_related(
        'customer', 'customer__principal'
    )

    upcoming = base.filter(
        expiry_date__gte=as_of,
        expiry_date__lte=as_of + timedelta(days=365),
    ).order_by('expiry_date', 'id')
    upcoming_count = 0
    for order in upcoming:
        scheduled_date = order.expiry_date - timedelta(days=order.remind_before_days)
        if scheduled_date > as_of:
            continue
        channels = ['employee']
        if order.order_type == 'sales':
            channels.extend(
                channel for channel in order.reminder_channels
                if channel in ('email', 'sms')
            )
        for channel in dict.fromkeys(channels):
            reminder = _claim_order_reminder(
                order, 'pre_expiry', channel, scheduled_date, as_of=as_of
            )
            if reminder is None:
                continue
            upcoming_count += 1
            result['attempted'] += 1
            outcome = (
                _send_employee_order_reminder(order, reminder, 'pre_expiry')
                if channel == 'employee'
                else _send_customer_order_reminder(order, reminder, channel)
            )
            result[outcome] += 1
            if upcoming_count >= limit:
                break
        if upcoming_count >= limit:
            break

    expired = base.filter(expiry_date__lt=as_of).exclude(
        expiry_reminders__trigger='expired',
        expiry_reminders__channel='employee',
        expiry_reminders__status__in=('accepted', 'suppressed'),
    ).distinct().order_by('-expiry_date', '-id')
    expired_count = 0
    for order in expired:
        reminder = _claim_order_reminder(
            order, 'expired', 'employee', order.expiry_date, as_of=as_of
        )
        if reminder is None:
            continue
        expired_count += 1
        result['attempted'] += 1
        outcome = _send_employee_order_reminder(order, reminder, 'expired')
        result[outcome] += 1
        if expired_count >= limit:
            break
    return result


def generate_renewal_plans(*, as_of=None, horizon_days=120, lead_days=45, actor=None):
    """Create idempotent renewal plans and actionable tasks for expiring contracts."""
    as_of = as_of or _local_date()
    horizon = as_of + timedelta(days=horizon_days)
    contracts = CustomerContract.objects.filter(
        delete_time=0,
        status__in=('approved', 'signed', 'executing'),
        end_date__gte=as_of,
        end_date__lte=horizon,
        customer__delete_time=0,
    ).select_related('customer', 'customer__principal').order_by('end_date', 'id')

    created_plans = []
    for contract in contracts:
        with transaction.atomic():
            locked_contract = CustomerContract.objects.select_for_update().select_related(
                'customer', 'customer__principal'
            ).get(pk=contract.pk)
            if RenewalPlan.active.filter(contract=locked_contract).exists():
                continue
            owner = _contract_owner(locked_contract)
            health_snapshot = snapshot_customer_health(
                locked_contract.customer, as_of=as_of, actor=actor
            )
            task_due_date = max(as_of, locked_contract.end_date - timedelta(days=lead_days))
            task = SalesTask.objects.create(
                title=f'续约：{locked_contract.name}',
                description=f'合同 {locked_contract.contract_number} 将于 {locked_contract.end_date:%Y-%m-%d} 到期',
                owner=owner,
                due_at=_day_start(task_due_date),
                customer=locked_contract.customer,
                created_by=actor,
                priority='high' if health_snapshot.level in ('risk', 'critical') else 'normal',
            )
            plan = RenewalPlan.objects.create(
                customer=locked_contract.customer,
                contract=locked_contract,
                owner=owner,
                health_snapshot=health_snapshot,
                task=task,
                renewal_date=locked_contract.end_date,
                target_amount=locked_contract.amount,
                next_action='确认续约范围、预算与决策时间表',
            )
            CRMEvent.objects.create(
                event_type='renewal_plan.created',
                aggregate_type='crm.renewal_plan',
                aggregate_id=str(plan.id),
                idempotency_key=f'renewal_plan.created:{plan.id}',
                payload={
                    'renewal_plan_id': plan.id,
                    'customer_id': plan.customer_id,
                    'contract_id': plan.contract_id,
                    'renewal_date': plan.renewal_date.isoformat(),
                    'health_score': health_snapshot.score,
                },
            )
            CRMAuditLog.objects.create(
                actor=actor,
                object_type='crm.renewal_plan',
                object_id=str(plan.id),
                action='renewal_plan_created',
                after_data={
                    'customer_id': plan.customer_id,
                    'contract_id': plan.contract_id,
                    'task_id': task.id,
                    'target_amount': str(plan.target_amount),
                },
                source='crm.customer_success',
            )
            created_plans.append(plan)
    return created_plans
