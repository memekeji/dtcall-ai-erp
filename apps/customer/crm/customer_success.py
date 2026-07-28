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
from apps.customer.models import CustomerContract, CustomerOrder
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


def snapshot_customer_health(customer, *, as_of=None, actor=None):
    """Create one evidence-linked health snapshot per customer and day."""
    as_of = as_of or timezone.localdate()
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


def generate_renewal_plans(*, as_of=None, horizon_days=120, lead_days=45, actor=None):
    """Create idempotent renewal plans and actionable tasks for expiring contracts."""
    as_of = as_of or timezone.localdate()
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

