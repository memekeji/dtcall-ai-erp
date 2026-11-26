from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    CargoAllocation,
    OverdueFulfillmentRequest,
    SalesOrderItem,
    StockInItem,
    CargoStatusEvent,
    DeliveryNote,
    DeliveryNoteItem,
    PurchaseFlowRecord,
    Shipment,
    ShipmentItem,
    TransportFee,
    TransportFeeAllocation,
    CargoInsuranceTask,
    WarehouseFeeRule,
    LogisticsChargeBill,
    FrameworkSettlement,
    ContractDeposit,
    QualityClaim,
    CargoLoan,
    CargoRepurchase,
)
from apps.finance.models import CustomerBalanceAccount, CustomerBalanceEntry


MONEY_QUANTUM = Decimal('0.01')


def _new_code(prefix):
    return f'{prefix}-{uuid4().hex[:16].upper()}'


def _sum(queryset, field):
    return queryset.aggregate(total=Sum(field))['total'] or Decimal('0')


def _event(sales_order, domain, event_type, status, **kwargs):
    return CargoStatusEvent.objects.create(
        sales_order=sales_order, domain=domain, event_type=event_type, status=status, **kwargs
    )


def _is_full_payment_terms(sales_order):
    normalized_terms = (sales_order.payment_terms or '').strip().replace(' ', '').replace('　', '')
    return normalized_terms in {'全款发货', '全款发货（本币）', '全款发货(本币)'}


def _validate_sales_contract(sales_order, require_signature=True):
    if sales_order.order_type != 'contract':
        return
    contract = sales_order.contract
    if contract is None:
        raise ValidationError('合同销售订单必须关联销售合同')
    if contract.check_status != 2:
        raise ValidationError('销售合同尚未审批通过，不能配货或发货')
    if require_signature and (not contract.sign_time or not contract.scan_file):
        raise ValidationError('销售合同回签日期和回签文件未完成，不能配货或发货')


def _validate_payment_terms(sales_order_item, quantity):
    """校验明确的收款条件，避免用模糊备注改变既有配货流程。"""
    terms = (sales_order_item.sales_order.payment_terms or '').strip()
    normalized_terms = terms.replace(' ', '').replace('　', '')
    full_terms = {'全款发货', '全款发货（本币）', '全款发货(本币)'}
    deposit_terms = {
        '定金发货', '定金发货（本币）', '定金发货(本币)',
    }
    if normalized_terms not in full_terms | deposit_terms:
        return

    from apps.finance.models import Income

    received = Income.objects.filter(order_id=sales_order_item.sales_order_id).aggregate(
        total=Sum('amount'),
    )['total'] or Decimal('0')
    if normalized_terms in full_terms:
        required = sales_order_item.sales_order.total_amount
        if received < required:
            raise ValidationError(f'付款条件为全款发货，订单累计回款 {received}，需达到 {required} 后才能配货')
        return

    required = (quantity * sales_order_item.unit_price).quantize(MONEY_QUANTUM)
    if received < required:
        raise ValidationError(f'付款条件为定金发货，本次配货需回款 {required}，当前累计回款 {received}')


@transaction.atomic
def create_purchase_flow(purchase_order_item, flow_type, quantity, **kwargs):
    try:
        quantity = Decimal(str(quantity))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('流向数量必须是有效数字')
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError('流向数量必须大于 0')
    if flow_type not in dict(PurchaseFlowRecord.FLOW_TYPE_CHOICES):
        raise ValidationError('不支持的采购流向类型')
    if flow_type == 'return' and not kwargs.get('return_stock_out'):
        raise ValidationError('退货流向必须关联退货出库单')
    if flow_type == 'sample' and not (kwargs.get('receiver') and kwargs.get('purpose')):
        raise ValidationError('样品流向必须填写接收方和用途')
    if flow_type == 'loss_abnormal' and not kwargs.get('purpose'):
        raise ValidationError('异常损耗必须填写原因')
    used = _sum(purchase_order_item.flow_records.all(), 'quantity')
    if used + quantity > purchase_order_item.quantity:
        raise ValidationError('采购流向数量超过采购明细可用数量')
    flow = PurchaseFlowRecord.objects.create(
        purchase_order_item=purchase_order_item,
        flow_id=_new_code('PF'),
        flow_type=flow_type,
        quantity=quantity,
        **kwargs,
    )
    return flow


@transaction.atomic
def create_logistics_charge_bill(*, warehouse, fee_type, period_start, period_end, quantity,
                                  customer=None, sales_order=None, delivery_note=None, created_by=None):
    """按有效收费标准生成仓储、堆存或自提转配送账单。"""
    if period_end < period_start:
        raise ValidationError('计费结束日期不能早于开始日期')
    quantity = Decimal(str(quantity))
    if not quantity.is_finite() or quantity < 0:
        raise ValidationError('计费数量必须是非负数字')
    rule = WarehouseFeeRule.objects.filter(
        warehouse=warehouse, fee_type=fee_type, is_active=True,
        effective_from__lte=period_end,
    ).filter(models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=period_start)).order_by('-effective_from').first()
    if not rule:
        raise ValidationError('未找到该仓库/费用类型的有效收费标准')
    elapsed_days = (period_end - period_start).days + 1
    billable_days = max(elapsed_days - rule.free_days, 0)
    if fee_type == 'pickup_delivery':
        billable_days = 1
    amount = (quantity * rule.unit_price * billable_days).quantize(MONEY_QUANTUM)
    return LogisticsChargeBill.objects.create(
        code=_new_code('LCB'), warehouse=warehouse, customer=customer,
        sales_order=sales_order, delivery_note=delivery_note, fee_type=fee_type,
        period_start=period_start, period_end=period_end, quantity=quantity,
        billable_days=billable_days, unit_price=rule.unit_price, amount=amount,
        created_by=created_by, status='pending',
    )


@transaction.atomic
def create_framework_settlement(*, purchase_order, settlement_date, actual_quantity,
                                payment_amount, market_unit_price, created_by=None):
    if purchase_order.order_type != 'blanket':
        raise ValidationError('只有框架采购单可以创建浮动价格结算')
    actual_quantity = Decimal(str(actual_quantity))
    payment_amount = Decimal(str(payment_amount))
    market_unit_price = Decimal(str(market_unit_price))
    if actual_quantity <= 0 or payment_amount < 0 or market_unit_price < 0:
        raise ValidationError('数量、付款金额和市场单价必须有效')
    derived = (payment_amount / actual_quantity).quantize(Decimal('0.0001'))
    difference = ((market_unit_price - derived) * actual_quantity).quantize(MONEY_QUANTUM)
    prior = purchase_order.framework_settlements.filter(status='approved').aggregate(total=Sum('carry_forward_amount'))['total'] or Decimal('0')
    return FrameworkSettlement.objects.create(
        code=_new_code('FST'), purchase_order=purchase_order, settlement_date=settlement_date,
        actual_quantity=actual_quantity, payment_amount=payment_amount,
        market_unit_price=market_unit_price, derived_unit_price=derived,
        difference_amount=difference, carry_forward_amount=(prior + difference).quantize(MONEY_QUANTUM),
        created_by=created_by,
    )


@transaction.atomic
def approve_framework_settlement(settlement, operator=None):
    settlement = FrameworkSettlement.objects.select_for_update().select_related('purchase_order').get(pk=settlement.pk)
    if settlement.status != 'pending':
        raise ValidationError('只有待审批结算单可以审批')
    for item in settlement.purchase_order.items.select_for_update():
        item.unit_cost = settlement.derived_unit_price
        item.save(update_fields=['unit_cost'])
    settlement.status = 'approved'
    settlement.approved_by = operator
    settlement.approved_at = timezone.now()
    settlement.save(update_fields=['status', 'approved_by', 'approved_at'])
    return settlement


@transaction.atomic
def create_repurchase(*, sales_order, item, quantity, repurchase_unit_price, created_by=None, remark=''):
    quantity = Decimal(str(quantity))
    repurchase_unit_price = Decimal(str(repurchase_unit_price))
    if quantity <= 0 or repurchase_unit_price < 0:
        raise ValidationError('回购数量和单价必须有效')
    order_item = sales_order.items.select_for_update().filter(item=item).first()
    if not order_item:
        raise ValidationError('回购物料不属于原销售订单')
    used = sales_order.repurchases.exclude(status='rejected').aggregate(total=Sum('quantity'))['total'] or Decimal('0')
    if sales_order.shipped_quantity > 0 or used + quantity > order_item.quantity:
        raise ValidationError('原销售订单已有交割或回购数量超过可回购数量')
    difference = ((order_item.unit_price - repurchase_unit_price) * quantity).quantize(MONEY_QUANTUM)
    repurchase = CargoRepurchase.objects.create(
        code=_new_code('RBP'), sales_order=sales_order, customer=sales_order.customer,
        item=item, quantity=quantity, original_unit_price=order_item.unit_price,
        repurchase_unit_price=repurchase_unit_price, difference_amount=difference,
        created_by=created_by, remark=remark,
    )
    account, _ = CustomerBalanceAccount.objects.select_for_update().get_or_create(customer=sales_order.customer)
    if difference:
        entry_type = 'credit' if difference > 0 else 'debit'
        entry = CustomerBalanceEntry.objects.create(
            account=account, entry_type=entry_type, amount=abs(difference),
            source_type='cargo_repurchase', source_id=repurchase.id,
            description=f'回购差价 {repurchase.code}', created_by=created_by,
        )
        account.balance = account.balance + difference
        account.save(update_fields=['balance', 'update_time'])
        repurchase.balance_entry_id = entry.id
        repurchase.save(update_fields=['balance_entry_id'])
    return repurchase


@transaction.atomic
def release_contract_deposit(deposit, execution_ratio):
    ratio = Decimal(str(execution_ratio))
    if ratio < 0 or ratio > 100:
        raise ValidationError('执行比例必须在 0 至 100 之间')
    deposit = ContractDeposit.objects.select_for_update().get(pk=deposit.pk)
    target = (deposit.amount * ratio / Decimal('100') * deposit.release_ratio / Decimal('100')).quantize(MONEY_QUANTUM)
    release_amount = max(target - deposit.released_amount, Decimal('0'))
    deposit.execution_ratio = ratio
    deposit.released_amount += release_amount
    deposit.status = 'released' if deposit.released_amount >= deposit.amount else ('partially_released' if release_amount else deposit.status)
    deposit.last_released_at = timezone.now() if release_amount else deposit.last_released_at
    deposit.save(update_fields=['execution_ratio', 'released_amount', 'status', 'last_released_at'])
    return deposit, release_amount


@transaction.atomic
def settle_quality_claim(claim, operator=None):
    claim = QualityClaim.objects.select_for_update().get(pk=claim.pk)
    if claim.status not in ('open', 'approved'):
        raise ValidationError('当前索赔单不能结算')
    claim.status = 'settled'
    claim.handler = operator
    claim.resolved_at = timezone.now()
    claim.save(update_fields=['status', 'handler', 'resolved_at'])
    return claim


@transaction.atomic
def register_cargo_loan_return(loan, returned_quantity):
    quantity = Decimal(str(returned_quantity))
    loan = CargoLoan.objects.select_for_update().get(pk=loan.pk)
    if quantity <= 0 or loan.returned_quantity + quantity > loan.quantity:
        raise ValidationError('归还数量超过借货余额')
    loan.returned_quantity += quantity
    loan.status = 'returned' if loan.returned_quantity >= loan.quantity else 'partial'
    loan.save(update_fields=['returned_quantity', 'status'])
    return loan


@transaction.atomic
def allocate_cargo(sales_order_item, stock_in_item, quantity, note=''):
    return _allocate_cargo(sales_order_item, stock_in_item, quantity, note)


def _allocate_cargo(sales_order_item, stock_in_item, quantity, note='', allow_overdue=False):
    try:
        quantity = Decimal(str(quantity))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('配货数量必须是有效数字')
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError('配货数量必须大于 0')
    if sales_order_item.item_id != stock_in_item.item_id:
        raise ValidationError('销售物料与入库批次物料不一致')
    _validate_sales_contract(
        sales_order_item.sales_order,
        require_signature=not _is_full_payment_terms(sales_order_item.sales_order),
    )
    _validate_payment_terms(sales_order_item, quantity)
    if sales_order_item.sales_order.trade_term.upper() != 'CIF' and CargoInsuranceTask.objects.filter(
        sales_order=sales_order_item.sales_order, status__in=['pending', 'rejected']
    ).exists():
        raise ValidationError('保险待办未完成，不能配货')
    from apps.customer.credit_control import validate_order_credit
    validate_order_credit(
        sales_order_item.sales_order.customer,
        quantity * sales_order_item.unit_price,
        allow_overdue=allow_overdue,
    )
    allocated_to_sales = _sum(
        CargoAllocation.objects.filter(sales_order_item=sales_order_item, status='active'), 'quantity'
    )
    if allocated_to_sales + quantity > sales_order_item.quantity:
        raise ValidationError('配货数量超过销售明细剩余数量')
    allocated_from_batch = _sum(
        CargoAllocation.objects.filter(stock_in_item=stock_in_item, status='active'), 'quantity'
    )
    if allocated_from_batch + quantity > stock_in_item.quantity:
        raise ValidationError('配货数量超过入库批次可用数量')
    allocation = CargoAllocation.objects.create(
        allocation_id=_new_code('AL'), sales_order_item=sales_order_item,
        stock_in_item=stock_in_item, quantity=quantity, note=note,
    )
    _event(
        sales_order_item.sales_order, 'fulfillment', 'cargo_allocated', 'allocated',
        sales_order_item=sales_order_item, note=f'配货 {quantity}，来源批次 {stock_in_item.batch_number}',
    )
    return allocation


@transaction.atomic
def submit_overdue_fulfillment_request(sales_order_item, stock_in_item, quantity, applicant):
    from apps.approval.services.business_approval import submit_business_record
    from apps.customer.credit_control import customer_has_overdue_receivable, validate_order_credit

    try:
        quantity = Decimal(str(quantity))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('配货数量必须是有效数字')
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError('配货数量必须大于 0')
    if sales_order_item.item_id != stock_in_item.item_id:
        raise ValidationError('销售物料与入库批次物料不一致')
    _validate_sales_contract(sales_order_item.sales_order)
    if not customer_has_overdue_receivable(sales_order_item.sales_order.customer):
        raise ValidationError('客户当前无逾期应收，无需提交逾期配货审批')
    if sales_order_item.sales_order.trade_term.upper() != 'CIF' and CargoInsuranceTask.objects.filter(
        sales_order=sales_order_item.sales_order, status__in=['pending', 'rejected']
    ).exists():
        raise ValidationError('保险待办未完成，不能配货')
    amount = quantity * sales_order_item.unit_price
    validate_order_credit(sales_order_item.sales_order.customer, amount, allow_overdue=True)
    allocated_to_sales = _sum(
        CargoAllocation.objects.filter(sales_order_item=sales_order_item, status='active'), 'quantity'
    )
    if allocated_to_sales + quantity > sales_order_item.quantity:
        raise ValidationError('配货数量超过销售明细剩余数量')
    allocated_from_batch = _sum(
        CargoAllocation.objects.filter(stock_in_item=stock_in_item, status='active'), 'quantity'
    )
    if allocated_from_batch + quantity > stock_in_item.quantity:
        raise ValidationError('配货数量超过入库批次可用数量')
    if OverdueFulfillmentRequest.objects.filter(
        sales_order_item=sales_order_item, stock_in_item=stock_in_item, status='pending',
    ).exists():
        raise ValidationError('该销售明细和入库批次已有待审批配货申请')
    request = OverdueFulfillmentRequest.objects.create(
        sales_order_item=sales_order_item, stock_in_item=stock_in_item,
        quantity=quantity, amount=amount, applicant=applicant,
    )
    try:
        approval = submit_business_record(request, 'overdue_fulfillment', applicant)
    except (ValueError, KeyError) as exc:
        raise ValidationError(str(exc)) from exc
    if not approval.tasks.filter(
        status='pending', handler__groups__name='业务经理', handler__is_active=True,
    ).exists():
        raise ValidationError('未配置有效的业务经理审批人，请先配置业务经理角色及审批节点')
    return request


@transaction.atomic
def complete_overdue_fulfillment_approval(approval):
    request = OverdueFulfillmentRequest.objects.select_for_update().get(pk=approval.business_id)
    if request.status != 'pending':
        raise ValidationError('该配货申请已处理，不能重复消费')
    if approval.status in (0, 3, 4):
        request.status = 'rejected' if approval.status == 3 else 'cancelled'
        request.save(update_fields=['status', 'update_time'])
        return request
    if approval.status != 2:
        return request
    sales_item = SalesOrderItem.objects.select_for_update().select_related(
        'sales_order__customer',
    ).get(pk=request.sales_order_item_id)
    stock_item = StockInItem.objects.select_for_update().select_related('stock_in').get(
        pk=request.stock_in_item_id,
    )
    if request.amount != request.quantity * sales_item.unit_price:
        raise ValidationError('销售订单价格已变化，请撤回后重新申请')
    allocation = _allocate_cargo(
        sales_item, stock_item, request.quantity,
        note=f'逾期应收经理审批通过，申请#{request.pk}',
        allow_overdue=True,
    )
    request.status = 'fulfilled'
    request.allocation = allocation
    request.save(update_fields=['status', 'allocation', 'update_time'])
    return request


@transaction.atomic
def create_shipment(sales_order, code, items, **fields):
    if not items:
        raise ValidationError('运输任务至少需要一条配货明细')
    _validate_sales_contract(sales_order)
    if sales_order.trade_term and sales_order.trade_term.upper() != 'CIF' and CargoInsuranceTask.objects.filter(
        sales_order=sales_order, status__in=['pending', 'rejected']
    ).exists():
        raise ValidationError('保险待办未完成，不能创建运输任务')
    shipment = Shipment.objects.create(sales_order=sales_order, code=code, **fields)
    for allocation, quantity in items:
        try:
            quantity = Decimal(str(quantity))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError('运输数量必须是有效数字')
        if not quantity.is_finite() or quantity <= 0:
            raise ValidationError('运输数量必须大于 0')
        if allocation.sales_order_item.sales_order_id != sales_order.id:
            raise ValidationError('运输任务明细与销售订单不一致')
        shipped = _sum(allocation.shipment_items.all(), 'quantity')
        if shipped + quantity > allocation.quantity:
            raise ValidationError('运输数量超过配货数量')
        ShipmentItem.objects.create(shipment=shipment, allocation=allocation, quantity=quantity)
    _event(
        sales_order, 'transport', 'shipment_created', shipment.status,
        shipment=shipment, next_action=shipment.next_action,
    )
    return shipment


@transaction.atomic
def complete_insurance_task(task, policy_reference, actor=None):
    policy_reference = (policy_reference or '').strip()
    if not policy_reference:
        raise ValidationError('必须填写保单号或保单附件')
    if task.status == 'completed':
        raise ValidationError('保险待办已完成')
    task.status = 'completed'
    task.policy_reference = policy_reference
    task.assignee = actor or task.assignee
    task.completed_at = timezone.now()
    task.save(update_fields=['status', 'policy_reference', 'assignee', 'completed_at', 'update_time'])
    return task


@transaction.atomic
def create_delivery_note(sales_order, code, items, **fields):
    if not items:
        raise ValidationError('送货单至少需要一条配货明细')
    _validate_sales_contract(sales_order)
    if sales_order.trade_term and sales_order.trade_term.upper() != 'CIF' and CargoInsuranceTask.objects.filter(
        sales_order=sales_order, status__in=['pending', 'rejected']
    ).exists():
        raise ValidationError('保险待办未完成，不能创建送货单')
    note = DeliveryNote.objects.create(
        sales_order=sales_order, customer=sales_order.customer, code=code, **fields
    )
    total_amount = Decimal('0')
    total_weight = Decimal('0')
    for allocation, quantity in items:
        try:
            quantity = Decimal(str(quantity))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError('送货数量必须是有效数字')
        if not quantity.is_finite() or quantity <= 0:
            raise ValidationError('送货数量必须大于 0')
        if allocation.sales_order_item.sales_order_id != sales_order.id:
            raise ValidationError('送货单明细与销售订单不一致')
        delivered = _sum(allocation.delivery_items.all(), 'quantity')
        if delivered + quantity > allocation.quantity:
            raise ValidationError('送货数量超过配货数量')
        unit_price = allocation.sales_order_item.unit_price
        weight = allocation.stock_in_item.item.weight * quantity
        DeliveryNoteItem.objects.create(
            delivery_note=note, allocation=allocation, quantity=quantity,
            unit_price=unit_price, amount=quantity * unit_price, weight=weight,
        )
        total_amount += quantity * unit_price
        total_weight += weight
    note.total_amount = total_amount
    note.total_weight = total_weight
    note.save(update_fields=['total_amount', 'total_weight', 'update_time'])
    _event(sales_order, 'delivery', 'delivery_note_created', note.status, delivery_note=note)
    return note


@transaction.atomic
def allocate_transport_fee(fee, delivery_notes, manual_amounts=None):
    if not fee.amount.is_finite() or fee.amount <= 0:
        raise ValidationError('运输费用必须大于 0')
    if fee.allocations.exists():
        raise ValidationError('运输费用已经分摊，不能重复分摊')
    notes = list(delivery_notes)
    if not notes:
        raise ValidationError('至少需要一张送货单')
    weights = [(note, _sum(note.items.all(), 'weight')) for note in notes]
    total_weight = sum((weight for _, weight in weights), Decimal('0'))
    if total_weight <= 0:
        raise ValidationError('送货单缺少有效重量，无法按重量分摊运输费')
    fee.total_weight = total_weight
    if manual_amounts is not None and not isinstance(manual_amounts, dict):
        raise ValidationError('人工分摊必须使用送货单ID到金额的对象')
    try:
        manual_amounts = {
            int(note_id): Decimal(str(amount)).quantize(MONEY_QUANTUM)
            for note_id, amount in (manual_amounts or {}).items()
        }
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('人工分摊金额必须是有效数字')
    if manual_amounts:
        note_ids = {note.id for note, _ in weights}
        if set(manual_amounts) != note_ids:
            raise ValidationError('人工分摊必须覆盖全部送货单且不能包含其他送货单')
        if any(not amount.is_finite() or amount < 0 for amount in manual_amounts.values()):
            raise ValidationError('人工分摊金额不能为负数')
        if sum(manual_amounts.values(), Decimal('0')) != fee.amount.quantize(MONEY_QUANTUM):
            raise ValidationError('人工分摊金额合计必须等于运输费用')
    remaining = fee.amount.quantize(MONEY_QUANTUM)
    allocations = []
    for index, (note, weight) in enumerate(weights):
        if manual_amounts:
            amount = manual_amounts[note.id]
        elif index == len(weights) - 1:
            amount = remaining
        else:
            amount = (fee.amount * weight / total_weight).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
            remaining -= amount
        allocation = TransportFeeAllocation.objects.create(
            fee=fee, delivery_note=note, amount=amount, weight=weight,
            ratio=(amount / fee.amount if manual_amounts else weight / total_weight).quantize(Decimal('0.000001')),
            manual_adjustment=bool(manual_amounts),
        )
        note.transport_fee = note.transport_fee + amount
        note.save(update_fields=['transport_fee', 'update_time'])
        allocations.append(allocation)
    fee.status = 'allocated'
    fee.save(update_fields=['total_weight', 'status', 'update_time'])
    return allocations


@transaction.atomic
def update_shipment(shipment, actor, **changes):
    allowed_fields = {'status', 'transport_status', 'customs_status', 'document_status', 'next_action'}
    if not changes or set(changes) - allowed_fields:
        raise ValidationError('仅支持更新运输、清关、单证状态和下一步待办')
    choices = {
        'status': dict(Shipment.STATUS_CHOICES),
        'customs_status': dict(Shipment.CUSTOMS_STATUS_CHOICES),
        'document_status': dict(Shipment.DOCUMENT_STATUS_CHOICES),
    }
    for field, value in changes.items():
        if field in choices and value not in choices[field]:
            raise ValidationError(f'{field} 状态值无效')
        if field == 'transport_status' and (not isinstance(value, str) or not value.strip()):
            raise ValidationError('运输状态不能为空')
    if 'status' in changes:
        allowed_transitions = {
            'planned': {'in_transit', 'cancelled', 'exception'},
            'in_transit': {'arrived', 'exception'},
            'arrived': {'released', 'delivered', 'exception'},
            'released': {'delivered', 'exception'},
            'delivered': set(),
            'exception': {'planned', 'in_transit', 'arrived', 'released', 'delivered', 'cancelled'},
            'cancelled': set(),
        }
        if changes['status'] not in allowed_transitions[shipment.status]:
            raise ValidationError(f'运输任务不能从“{shipment.get_status_display()}”变更为“{dict(Shipment.STATUS_CHOICES).get(changes["status"])}”')
    for field, value in changes.items():
        setattr(shipment, field, value)
    shipment.save(update_fields=[*changes, 'update_time'])
    domain = 'transport'
    if 'customs_status' in changes:
        domain = 'customs'
    elif 'document_status' in changes:
        domain = 'document'
    is_exception = any(value == 'exception' for key, value in changes.items() if key.endswith('status'))
    _event(
        shipment.sales_order, domain, 'shipment_stage_updated',
        changes.get('status') or changes.get('transport_status') or changes.get('customs_status')
        or changes.get('document_status') or shipment.status,
        shipment=shipment, actor=actor, next_action=shipment.next_action,
        is_exception=is_exception, note='；'.join(f'{key}={value}' for key, value in changes.items()),
    )
    return shipment


def get_sales_order_trace(sales_order):
    allocations = list(
        sales_order.items.select_related('item').prefetch_related(
            'cargo_allocations__stock_in_item__stock_in__warehouse',
            'cargo_allocations__shipment_items__shipment',
            'cargo_allocations__delivery_items__delivery_note',
        ).all()
    )
    cargo = []
    next_actions = []
    stages = {}
    allocated_quantity = Decimal('0')
    delivered_quantity = Decimal('0')
    for order_item in allocations:
        for allocation in order_item.cargo_allocations.filter(status='active'):
            allocated_quantity += allocation.quantity
            delivered = _sum(allocation.delivery_items.all(), 'quantity')
            delivered_quantity += delivered
            shipment_rows = list(allocation.shipment_items.select_related('shipment').order_by('id'))
            shipment_data = [{
                'code': row.shipment.code,
                'quantity': row.quantity,
                'status': row.shipment.status,
                'transport_status': row.shipment.transport_status,
                'customs_status': row.shipment.customs_status,
                'document_status': row.shipment.document_status,
                'tracking_no': row.shipment.tracking_no,
                'origin': row.shipment.origin,
                'destination': row.shipment.destination,
                'next_action': row.shipment.next_action,
            } for row in shipment_rows]
            shipment_obj = shipment_rows[-1].shipment if shipment_rows else None
            next_actions.extend(row['next_action'] for row in shipment_data if row['next_action'])
            if delivered >= allocation.quantity:
                stage = 'delivered'
                location = allocation.delivery_items.order_by('-id').first().delivery_note.customer.name
            elif shipment_obj:
                stage = shipment_obj.status
                location = shipment_obj.destination or shipment_obj.origin or allocation.stock_in_item.stock_in.warehouse.name
            else:
                stage = 'in_stock'
                location = allocation.stock_in_item.stock_in.warehouse.name
                next_actions.append('创建运输任务或送货单')
            if shipment_obj:
                stages['transport'] = shipment_obj.transport_status
                stages['customs'] = shipment_obj.customs_status
                stages['document'] = shipment_obj.document_status
            stages['delivery'] = 'delivered' if delivered >= allocation.quantity else 'pending'
            stages.setdefault('inventory', 'allocated')
            cargo.append({
                'allocation_id': allocation.allocation_id,
                'sales_order_item_id': order_item.id,
                'purchase_order_code': allocation.stock_in_item.purchase_order_item.purchase_order.code
                if allocation.stock_in_item.purchase_order_item_id else '',
                'batch_number': allocation.stock_in_item.batch_number,
                'quantity': allocation.quantity,
                'delivered_quantity': delivered,
                'stage': stage,
                'location': location,
                'shipments': shipment_data,
            })
    return {
        'sales_order_id': sales_order.id,
        'allocated_quantity': allocated_quantity,
        'delivered_quantity': delivered_quantity,
        'cargo': cargo,
        'stages': stages,
        'next_actions': list(dict.fromkeys(next_actions)),
        'events': list(sales_order.cargo_events.values('domain', 'event_type', 'status', 'next_action', 'occurred_at')),
    }
