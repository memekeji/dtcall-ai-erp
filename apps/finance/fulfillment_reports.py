from datetime import datetime
from decimal import Decimal

from django.db.models import Sum
from django.http import JsonResponse
from django.utils import timezone
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.views import View

from apps.inventory.models import DeliveryNote, DeliveryNoteFee
from .models import CostAllocation
from .access import finance_scope


class DeliveryProfitReportView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """按送货单汇总已核实的月度毛利和净利润。"""

    permission_required = 'finance.view_statistics'

    def get(self, request):
        period = (request.GET.get('period') or timezone.now().date().strftime('%Y-%m')).strip()
        try:
            report = monthly_delivery_profit(
                period,
                customer_id=request.GET.get('customer_id') or None,
                item_id=request.GET.get('item_id') or None,
                supplier_id=request.GET.get('supplier_id') or None,
                user=request.user,
            )
        except (TypeError, ValueError):
            return JsonResponse({'code': 1, 'msg': '统计期间或筛选条件无效'}, status=400)
        return JsonResponse({'code': 0, 'msg': 'success', 'data': report}, json_dumps_params={'default': str})


def monthly_delivery_profit(period, customer_id=None, item_id=None, supplier_id=None, user=None):
    """Return auditable delivery profit; missing source costs are reported, never treated as zero."""
    period = (period or '').strip()
    report_date = datetime.strptime(period, '%Y-%m').date()
    if report_date.strftime('%Y-%m') != period:
        raise ValueError('统计期间必须使用 YYYY-MM 格式')
    customer_id = int(customer_id) if customer_id else None
    item_id = int(item_id) if item_id else None
    supplier_id = int(supplier_id) if supplier_id else None
    queryset = DeliveryNote.objects.filter(
        status='delivered', delivery_date__year=report_date.year, delivery_date__month=report_date.month
    ).prefetch_related(
        'items__allocation__stock_in_item__purchase_order_item__purchase_order__supplier',
        'items__allocation__stock_in_item__item', 'transport_fee_allocations', 'imported_fees',
    )
    if user is not None:
        queryset = finance_scope(user, queryset)
    if customer_id:
        queryset = queryset.filter(customer_id=customer_id)
    sales_amount = Decimal('0')
    purchase_cost = Decimal('0')
    transport_fee = Decimal('0')
    missing_costs = []
    rows = []
    for note in queryset:
        note_sales = Decimal('0')
        note_cost = Decimal('0')
        note_weight = Decimal('0')
        for line in note.items.all():
            allocation = line.allocation
            source = allocation.stock_in_item
            if item_id and source.item_id != int(item_id):
                continue
            if supplier_id and (
                not source.purchase_order_item_id
                or source.purchase_order_item.purchase_order.supplier_id != supplier_id
            ):
                continue
            note_sales += line.amount
            note_weight += line.weight
            if source.unit_cost is None or source.unit_cost <= 0 or not source.purchase_order_item_id:
                missing_costs.append({'delivery_note': note.code, 'batch': source.batch_number, 'quantity': str(line.quantity)})
            else:
                note_cost += line.quantity * source.unit_cost
        matched_transport = note.transport_fee_allocations.aggregate(total=Sum('amount'))['total'] or Decimal('0')
        matched_imported = note.imported_fees.filter(status='confirmed').aggregate(total=Sum('amount'))['total'] or Decimal('0')
        if item_id or supplier_id:
            matched_transport = (
                matched_transport * note_weight / note.total_weight
                if note.total_weight else Decimal('0')
            )
            matched_imported = (
                matched_imported * note_weight / note.total_weight
                if note.total_weight else Decimal('0')
            )
        matched_transport += matched_imported
        if not note_sales:
            continue
        sales_amount += note_sales
        purchase_cost += note_cost
        transport_fee += matched_transport
        rows.append({'delivery_note': note.code, 'sales_amount': note_sales, 'purchase_cost': note_cost, 'transport_fee': matched_transport, 'weight': note_weight})
    gross_profit = sales_amount - purchase_cost
    overhead_queryset = CostAllocation.objects.filter(period=period, status='allocated')
    if user is not None:
        overhead_queryset = finance_scope(user, overhead_queryset)
    overhead = overhead_queryset.aggregate(total=Sum('total_amount'))['total'] or Decimal('0')
    return {
        'period': period, 'sales_amount': sales_amount.quantize(Decimal('0.01')),
        'purchase_cost': purchase_cost.quantize(Decimal('0.01')), 'gross_profit': gross_profit.quantize(Decimal('0.01')),
        'transport_fee': transport_fee.quantize(Decimal('0.01')), 'unallocated_cost': overhead.quantize(Decimal('0.01')),
        'net_profit': (gross_profit - transport_fee - overhead).quantize(Decimal('0.01')),
        'missing_costs': missing_costs, 'rows': rows,
    }
