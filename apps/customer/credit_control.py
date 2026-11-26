from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.utils import timezone

from apps.finance.models import AccountsReceivable
from .models import CustomerCreditProfile


def customer_has_overdue_receivable(customer):
    return AccountsReceivable.objects.filter(customer_id=customer.id).filter(
        status='overdue'
    ).exists() or AccountsReceivable.objects.filter(
        customer_id=customer.id, due_date__lt=timezone.now().date()
    ).exclude(status='settled').exists()


def validate_order_credit(customer, amount, allow_overdue=False):
    overdue = customer_has_overdue_receivable(customer)
    if overdue and not allow_overdue:
        raise ValidationError('客户存在逾期应收，需业务经理审批后才能配货')
    profile = CustomerCreditProfile.objects.filter(customer_id=customer.id).first()
    if profile is None or not profile.is_active:
        return None
    amount = Decimal(str(amount))
    remaining = profile.remaining_limit()
    if amount > remaining:
        raise ValidationError(f'授信额度不足，剩余额度 {remaining}，本次需要 {amount}')
    return remaining - amount
