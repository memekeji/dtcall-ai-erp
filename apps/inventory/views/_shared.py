from decimal import Decimal
import json
import logging

from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.user.models import Admin
from ..models import Warehouse, LogisticsChargeBill, InventoryAccountingProfile
from apps.finance.models import LedgerVoucher, LedgerVoucherLine

logger = logging.getLogger('apps.inventory.views')


def filter_logistics_charge_bills(params):
    """Apply the shared bill filters used by the list and CSV export endpoints."""
    queryset = LogisticsChargeBill.objects.select_related(
        'warehouse', 'customer', 'sales_order', 'delivery_note'
    )
    for field in ('warehouse_id', 'customer_id', 'sales_order_id', 'delivery_note_id', 'fee_type', 'status'):
        value = params.get(field)
        if value:
            if field.endswith('_id'):
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    raise ValidationError('关联筛选条件必须为有效编号')
                if value < 1:
                    raise ValidationError('关联筛选条件必须为有效编号')
            queryset = queryset.filter(**{field: value})
    for field, lookup in (
        ('customer', 'customer__name__icontains'),
        ('sales_order', 'sales_order__code__icontains'),
        ('delivery_note', 'delivery_note__code__icontains'),
    ):
        value = params.get(field)
        if value:
            queryset = queryset.filter(**{lookup: value.strip()})

    start_date = params.get('start_date')
    end_date = params.get('end_date')
    if start_date:
        start_date = parse_date(start_date)
        if start_date is None:
            raise ValidationError('开始日期格式无效')
    if end_date:
        end_date = parse_date(end_date)
        if end_date is None:
            raise ValidationError('结束日期格式无效')
    if start_date and end_date and start_date > end_date:
        raise ValidationError('开始日期不能晚于结束日期')
    if start_date:
        queryset = queryset.filter(period_end__gte=start_date)
    if end_date:
        queryset = queryset.filter(period_start__lte=end_date)
    return queryset.order_by('-period_end', '-id')


def csv_safe_cell(value):
    value = str(value if value is not None else '')
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value


def get_default_warehouse():
    try:
        return Warehouse.objects.filter(status=1).first()
    except Exception as e:
        logger.error(f"获取默认仓库失败: {e}")
        return None


def generate_code(prefix):
    now = timezone.now()
    code = f"{prefix}{now.strftime('%Y%m%d%H%M%S%f')}"
    return code


def get_request_data(request):
    try:
        return json.loads(request.body or '{}')
    except (TypeError, ValueError, json.JSONDecodeError):
        raise ValueError('请求数据不是有效的 JSON')


def update_purchase_order_receipt_totals(order):
    order_lines = list(order.items.select_for_update())
    order.received_quantity = sum(
        (line.received_quantity for line in order_lines), Decimal('0'))
    order.received_amount = sum(
        (line.received_quantity * line.unit_price for line in order_lines), Decimal('0'))
    order.actual_date = timezone.now().date()
    order.status = 4 if all(
        line.received_quantity >= line.quantity for line in order_lines) else 3
    order.save(update_fields=[
        'received_quantity', 'received_amount', 'actual_date', 'status'])


def update_sales_order_shipment_totals(order):
    order_lines = list(order.items.select_for_update())
    order.shipped_quantity = sum(
        (line.shipped_quantity for line in order_lines), Decimal('0'))
    order.shipped_amount = sum(
        (line.amount * line.shipped_quantity / line.quantity
         for line in order_lines if line.quantity), Decimal('0'))
    order.actual_date = timezone.now().date()
    if all(line.shipped_quantity >= line.quantity for line in order_lines):
        order.status = 4
    elif any(line.shipped_quantity > 0 for line in order_lines):
        order.status = 3
    else:
        order.status = 2
    order.save(update_fields=[
        'shipped_quantity', 'shipped_amount', 'actual_date', 'status'])


def create_inventory_voucher(source_type, source_id, code, summary, amount, debit_field, credit_field):
    """Create a balanced draft voucher once, when a complete mapping is enabled."""
    amount = Decimal(str(amount or '0')).quantize(Decimal('0.01'))
    if amount <= 0:
        return None
    profile = InventoryAccountingProfile.objects.filter(is_active=True).order_by('id').first()
    if not profile or not profile.is_complete():
        return None
    debit_account = getattr(profile, f'{debit_field}_id')
    credit_account = getattr(profile, f'{credit_field}_id')
    voucher = LedgerVoucher.objects.filter(source_type=source_type, source_id=source_id).first()
    if voucher:
        return voucher
    voucher = LedgerVoucher.objects.create(
        voucher_no=f'INV-{code}', voucher_date=timezone.now().date(), summary=summary,
        debit_amount=amount, credit_amount=amount, source_type=source_type,
        source_id=source_id, status='draft', create_time=int(timezone.now().timestamp()),
    )
    LedgerVoucherLine.objects.bulk_create([
        LedgerVoucherLine(
            voucher=voucher, account_id=debit_account, summary=summary,
            debit_amount=amount, credit_amount=Decimal('0'),
            create_time=int(timezone.now().timestamp())),
        LedgerVoucherLine(
            voucher=voucher, account_id=credit_account, summary=summary,
            debit_amount=Decimal('0'), credit_amount=amount,
            create_time=int(timezone.now().timestamp())),
    ])
    return voucher


def get_request_admin(request):
    """Return the authenticated inventory operator when present."""
    user = getattr(request, 'user', None)
    if isinstance(user, Admin) and user.pk:
        return user
    admin_id = request.session.get('admin_id') if hasattr(request, 'session') else None
    return Admin.objects.filter(pk=admin_id).first() if admin_id else None


class InventoryMixin:
    default_page_size = 20
    max_page_size = 100

    @classmethod
    def as_view(cls, actions):
        def view(request, *args, **kwargs):
            action = actions.get(request.method.lower())
            if not action:
                return JsonResponse({'code': 405, 'msg': '请求方法不支持'}, status=405)
            handler = getattr(cls(), action)
            return handler(request, *args, **kwargs)
        return login_required(view)

    def get_queryset(self, model, request):
        queryset = model.objects.all()
        return queryset

    def paginate_queryset(self, request, queryset):
        """Paginate Layui table requests while preserving selector API compatibility."""
        if 'page' not in request.GET:
            return queryset, queryset.count()

        def get_positive_int(value, default, maximum=None):
            try:
                value = int(value)
            except (TypeError, ValueError):
                return default
            if value < 1:
                return default
            return min(value, maximum) if maximum else value

        page = get_positive_int(request.GET.get('page'), 1)
        limit = get_positive_int(
            request.GET.get('limit'), self.default_page_size, self.max_page_size)
        total = queryset.count()
        offset = (page - 1) * limit
        return queryset[offset:offset + limit], total


__all__ = [
    'filter_logistics_charge_bills',
    'csv_safe_cell',
    'get_default_warehouse',
    'generate_code',
    'get_request_data',
    'update_purchase_order_receipt_totals',
    'update_sales_order_shipment_totals',
    'create_inventory_voucher',
    'get_request_admin',
    'InventoryMixin',
]
