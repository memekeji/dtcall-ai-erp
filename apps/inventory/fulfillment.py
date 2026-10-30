from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    CargoAllocation,
    CargoStatusEvent,
    DeliveryNote,
    DeliveryNoteItem,
    PurchaseFlowRecord,
    Shipment,
    ShipmentItem,
    TransportFee,
    TransportFeeAllocation,
    CargoInsuranceTask,
)


MONEY_QUANTUM = Decimal('0.01')


def _new_code(prefix):
    return f'{prefix}-{uuid4().hex[:16].upper()}'


def _sum(queryset, field):
    return queryset.aggregate(total=Sum(field))['total'] or Decimal('0')


def _event(sales_order, domain, event_type, status, **kwargs):
    return CargoStatusEvent.objects.create(
        sales_order=sales_order, domain=domain, event_type=event_type, status=status, **kwargs
    )


def _validate_sales_contract(sales_order):
    if sales_order.order_type != 'contract':
        return
    contract = sales_order.contract
    if contract is None:
        raise ValidationError('合同销售订单必须关联销售合同')
    if contract.check_status != 2:
        raise ValidationError('销售合同尚未审批通过，不能配货或发货')
    if not contract.sign_time or not contract.scan_file:
        raise ValidationError('销售合同回签日期和回签文件未完成，不能配货或发货')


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
def allocate_cargo(sales_order_item, stock_in_item, quantity, note=''):
    try:
        quantity = Decimal(str(quantity))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('配货数量必须是有效数字')
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError('配货数量必须大于 0')
    if sales_order_item.item_id != stock_in_item.item_id:
        raise ValidationError('销售物料与入库批次物料不一致')
    _validate_sales_contract(sales_order_item.sales_order)
    if sales_order_item.sales_order.trade_term.upper() != 'CIF' and CargoInsuranceTask.objects.filter(
        sales_order=sales_order_item.sales_order, status__in=['pending', 'rejected']
    ).exists():
        raise ValidationError('保险待办未完成，不能配货')
    from apps.customer.credit_control import validate_order_credit
    validate_order_credit(
        sales_order_item.sales_order.customer,
        quantity * sales_order_item.unit_price,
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
