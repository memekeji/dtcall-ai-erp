from decimal import Decimal
import logging
from datetime import timedelta

from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.db import transaction
from django.db.models import Sum, Count, Q
from django.utils import timezone

from apps.finance.models import ChartOfAccount
from ..models import (
    Inventory, StockTransaction, InventoryCostAdjustment,
    InventoryAccountingProfile, InventoryAlert,
)
from ._shared import *

logger = logging.getLogger('apps.inventory.views')


class InventoryCostAdjustmentView(InventoryMixin):
    def list(self, request):
        queryset = InventoryCostAdjustment.objects.select_related(
            'inventory__item', 'inventory__warehouse', 'creator', 'approver')
        queryset, count = self.paginate_queryset(request, queryset)
        return JsonResponse({'code': 0, 'msg': 'success', 'count': count, 'data': [{
            'id': adjustment.id,
            'code': adjustment.code,
            'inventory_id': adjustment.inventory_id,
            'item_name': adjustment.inventory.item.name,
            'warehouse_name': adjustment.inventory.warehouse.name,
            'batch_number': adjustment.inventory.batch_number,
            'before_unit_cost': str(adjustment.before_unit_cost),
            'new_unit_cost': str(adjustment.new_unit_cost),
            'quantity': str(adjustment.quantity),
            'adjustment_amount': str(adjustment.adjustment_amount),
            'status': adjustment.status,
            'status_display': adjustment.get_status_display(),
            'remark': adjustment.remark,
            'create_time': adjustment.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for adjustment in queryset]})

    @transaction.atomic
    def create(self, request):
        try:
            data = get_request_data(request)
            inventory = get_object_or_404(Inventory.objects.select_for_update(), pk=data.get('inventory_id'))
            new_unit_cost = Decimal(str(data.get('new_unit_cost') or '0'))
            if new_unit_cost < 0:
                raise ValueError('调整后单位成本不能小于 0')
            adjustment = InventoryCostAdjustment.objects.create(
                code=generate_code('COST'),
                inventory=inventory,
                before_unit_cost=inventory.unit_cost,
                new_unit_cost=new_unit_cost,
                quantity=inventory.quantity,
                adjustment_amount=(new_unit_cost - inventory.unit_cost) * inventory.quantity,
                creator=get_request_admin(request),
                remark=data.get('remark', ''),
            )
            return JsonResponse({'code': 0, 'msg': '成本调整单已提交审批', 'data': {'id': adjustment.id}})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def approve(self, request, pk):
        try:
            adjustment = get_object_or_404(
                InventoryCostAdjustment.objects.select_for_update().select_related('inventory'), pk=pk)
            if adjustment.status != 'pending':
                return JsonResponse({'code': 1, 'msg': '只有待审批成本调整单可以审批'})
            inventory = Inventory.objects.select_for_update().get(pk=adjustment.inventory_id)
            if inventory.unit_cost != adjustment.before_unit_cost:
                return JsonResponse({'code': 1, 'msg': '库存成本已变化，请重新提交成本调整单'})
            before_cost = inventory.unit_cost
            inventory.unit_cost = adjustment.new_unit_cost
            inventory.last_movement_date = timezone.now()
            inventory.save()
            adjustment.quantity = inventory.quantity
            adjustment.adjustment_amount = (adjustment.new_unit_cost - before_cost) * inventory.quantity
            adjustment.status = 'approved'
            adjustment.approver = get_request_admin(request)
            adjustment.approve_time = timezone.now()
            adjustment.save(update_fields=[
                'quantity', 'adjustment_amount', 'status', 'approver', 'approve_time', 'update_time'])
            StockTransaction.objects.create(
                transaction_type='adjustment', transaction_code=adjustment.code,
                item=inventory.item, warehouse=inventory.warehouse, location=inventory.location,
                batch_number=inventory.batch_number, quantity=Decimal('0'),
                unit_cost=adjustment.new_unit_cost, total_cost=adjustment.adjustment_amount,
                before_quantity=inventory.quantity, after_quantity=inventory.quantity,
                reference_type='InventoryCostAdjustment', reference_id=adjustment.id,
                reference_code=adjustment.code, operator=adjustment.approver,
                remark=adjustment.remark or '库存批次成本审批调整',
            )
            if adjustment.adjustment_amount >= 0:
                debit_field, credit_field = 'inventory_account', 'cost_variance_account'
            else:
                debit_field, credit_field = 'cost_variance_account', 'inventory_account'
            create_inventory_voucher(
                'inventory_cost_adjustment', adjustment.id, adjustment.code,
                f'库存成本调整 {adjustment.code}', abs(adjustment.adjustment_amount),
                debit_field, credit_field)
            return JsonResponse({'code': 0, 'msg': '成本调整已审批并生效'})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


class InventoryAccountingProfileView(InventoryMixin):
    def get(self, request):
        profile = InventoryAccountingProfile.objects.order_by('id').first()
        accounts = ChartOfAccount.objects.filter(status='active').order_by('code')
        return JsonResponse({'code': 0, 'msg': 'success', 'data': {
            'profile': {
                'id': profile.id if profile else None,
                'inventory_account_id': profile.inventory_account_id if profile else None,
                'purchase_clearing_account_id': profile.purchase_clearing_account_id if profile else None,
                'cost_of_sales_account_id': profile.cost_of_sales_account_id if profile else None,
                'cost_variance_account_id': profile.cost_variance_account_id if profile else None,
                'is_active': profile.is_active if profile else False,
            },
            'accounts': [{'id': account.id, 'code': account.code, 'name': account.name}
                         for account in accounts],
        }})

    @transaction.atomic
    def update(self, request):
        try:
            data = get_request_data(request)
            account_fields = [
                'inventory_account_id', 'purchase_clearing_account_id',
                'cost_of_sales_account_id', 'cost_variance_account_id',
            ]
            account_ids = [data.get(field) for field in account_fields]
            if any(not account_id for account_id in account_ids):
                raise ValueError('请完整配置存货、采购暂估、主营业务成本和成本差异科目')
            if ChartOfAccount.objects.filter(id__in=account_ids, status='active').count() != 4:
                raise ValueError('所选会计科目不存在或已停用')
            profile = InventoryAccountingProfile.objects.order_by('id').first()
            if not profile:
                profile = InventoryAccountingProfile.objects.create()
            for field in account_fields:
                setattr(profile, field, data[field])
            profile.is_active = bool(data.get('is_active', True))
            profile.save(update_fields=account_fields + ['is_active', 'update_time'])
            return JsonResponse({'code': 0, 'msg': '库存会计配置已保存'})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


class InventoryAlertView(InventoryMixin):
    def list(self, request):
        queryset = InventoryAlert.objects.select_related(
            'item', 'warehouse', 'handler').all()

        alert_type = request.GET.get('alert_type')
        status = request.GET.get('status')

        if alert_type:
            queryset = queryset.filter(alert_type=alert_type)
        if status:
            queryset = queryset.filter(status=status)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': alert.id,
            'item_id': alert.item_id,
            'item_code': alert.item.code,
            'item_name': alert.item.name,
            'warehouse_id': alert.warehouse_id,
            'warehouse_name': alert.warehouse.name,
            'batch_number': alert.batch_number,
            'expiry_date': alert.expiry_date.isoformat() if alert.expiry_date else '',
            'alert_type': alert.alert_type,
            'alert_type_display': alert.get_alert_type_display(),
            'current_quantity': str(alert.current_quantity),
            'threshold_value': str(alert.threshold_value),
            'message': alert.message,
            'status': alert.status,
            'status_display': '已处理' if alert.status == 2 else ('已忽略' if alert.status == 3 else '未处理'),
            'handler_name': alert.handler.name if alert.handler else '',
            'handle_time': alert.handle_time.strftime('%Y-%m-%d %H:%M:%S') if alert.handle_time else '',
            'create_time': alert.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for alert in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})

    @transaction.atomic
    def handle(self, request, pk):
        try:
            data = get_request_data(request)
            alert = get_object_or_404(InventoryAlert.objects.select_for_update(), pk=pk)
            if alert.status != 1:
                return JsonResponse({'code': 1, 'msg': '该预警已处理'})
            alert.status = 2
            alert.handler = get_request_admin(request)
            alert.handle_time = timezone.now()
            alert.handle_remark = data.get('remark', '')
            alert.save(update_fields=['status', 'handler', 'handle_time', 'handle_remark'])
            return JsonResponse({'code': 0, 'msg': '预警已处理'})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def refresh_expiring(self, request):
        try:
            data = get_request_data(request)
            days = int(data.get('days', 30))
            if days < 0:
                raise ValueError('预警天数不能小于 0')
            threshold = timezone.now().date() + timedelta(days=days)
            inventories = Inventory.objects.select_for_update().select_related(
                'item', 'warehouse').filter(
                quantity__gt=0,
                expiry_date__isnull=False,
                expiry_date__lte=threshold,
            )
            created_count = 0
            for inventory in inventories:
                message = (
                    f'批次 {inventory.batch_number or "未标记"} 将于 '
                    f'{inventory.expiry_date:%Y-%m-%d} 到期，当前库存 {inventory.quantity}')
                alert, created = InventoryAlert.objects.get_or_create(
                    item=inventory.item,
                    warehouse=inventory.warehouse,
                    batch_number=inventory.batch_number,
                    alert_type='expiring',
                    status=1,
                    defaults={
                        'expiry_date': inventory.expiry_date,
                        'current_quantity': inventory.quantity,
                        'threshold_value': days,
                        'message': message,
                    },
                )
                if not created:
                    alert.expiry_date = inventory.expiry_date
                    alert.current_quantity = inventory.quantity
                    alert.threshold_value = days
                    alert.message = message
                    alert.save(update_fields=[
                        'expiry_date', 'current_quantity', 'threshold_value', 'message'])
                created_count += int(created)
            return JsonResponse({
                'code': 0,
                'msg': '效期预警已刷新',
                'data': {'count': inventories.count(), 'created': created_count, 'days': days},
            })
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


class InventoryReportView(InventoryMixin):
    def summary(self, request):
        try:
            warehouse_id = request.GET.get('warehouse_id')
            category_id = request.GET.get('category_id')

            queryset = Inventory.objects.select_related('item', 'warehouse')

            if warehouse_id:
                queryset = queryset.filter(warehouse_id=warehouse_id)
            if category_id:
                queryset = queryset.filter(item__category_id=category_id)

            summary = queryset.aggregate(
                total_items=Count('id', distinct=True),
                total_quantity=Sum('quantity'),
                total_value=Sum('total_cost')
            )

            by_category = queryset.values('item__category__name').annotate(
                quantity=Sum('quantity'),
                value=Sum('total_cost')
            )

            by_warehouse = queryset.values('warehouse__name').annotate(
                quantity=Sum('quantity'),
                value=Sum('total_cost')
            )

            data = {
                'summary': {
                    'total_items': summary['total_items'] or 0,
                    'total_quantity': str(summary['total_quantity'] or 0),
                    'total_value': str(summary['total_value'] or 0),
                },
                'by_category': list(by_category),
                'by_warehouse': list(by_warehouse),
            }

            return JsonResponse({'code': 0, 'msg': 'success', 'data': data})
        except Exception as e:
            logger.error(f"生成库存汇总报表失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def transaction(self, request):
        try:
            start_date = request.GET.get('start_date')
            end_date = request.GET.get('end_date')
            transaction_type = request.GET.get('transaction_type')

            queryset = StockTransaction.objects.select_related(
                'item', 'warehouse')

            if start_date:
                queryset = queryset.filter(create_time__gte=start_date)
            if end_date:
                queryset = queryset.filter(create_time__lte=end_date)
            if transaction_type:
                queryset = queryset.filter(transaction_type=transaction_type)

            queryset = queryset.order_by('-create_time')

            summary = queryset.aggregate(
                total_in=Sum(
                    'quantity', filter=Q(
                        transaction_type='stock_in')), total_out=Sum(
                    'quantity', filter=Q(
                        transaction_type='stock_out')), )

            summary_data = {
                'total_in': str(summary['total_in'] or 0),
                'total_out': str(summary['total_out'] or 0),
            }

            def serialize_transaction(t):
                return {
                    'id': t.id,
                    'transaction_type': t.transaction_type,
                    'transaction_type_display': t.get_transaction_type_display(),
                    'transaction_code': t.transaction_code,
                    'item_code': t.item.code,
                    'item_name': t.item.name,
                    'warehouse_name': t.warehouse.name,
                    'quantity': str(t.quantity),
                    'before_quantity': str(t.before_quantity),
                    'after_quantity': str(t.after_quantity),
                    'operator_name': t.operator.name if t.operator else '',
                    'create_time': t.create_time.strftime('%Y-%m-%d %H:%M:%S'),
                }

            if 'page' in request.GET:
                page_queryset, count = self.paginate_queryset(request, queryset)
                return JsonResponse({
                    'code': 0,
                    'msg': 'success',
                    'count': count,
                    'data': [serialize_transaction(t) for t in page_queryset],
                })

            return JsonResponse({'code': 0, 'msg': 'success', 'data': {
                'summary': summary_data,
                'transactions': [serialize_transaction(t) for t in queryset[:100]],
            }})
        except Exception as e:
            logger.error(f"生成库存变动报表失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def valuation(self, request):
        queryset = Inventory.objects.select_related('item', 'warehouse', 'location').filter(quantity__gt=0)
        warehouse_id = request.GET.get('warehouse_id')
        if warehouse_id:
            queryset = queryset.filter(warehouse_id=warehouse_id)
        data = [{
            'inventory_id': inventory.id,
            'item_code': inventory.item.code,
            'item_name': inventory.item.name,
            'warehouse_name': inventory.warehouse.name,
            'location_name': inventory.location.name if inventory.location else '',
            'batch_number': inventory.batch_number,
            'quantity': str(inventory.quantity),
            'locked_quantity': str(inventory.locked_quantity),
            'available_quantity': str(inventory.available_quantity),
            'unit_cost': str(inventory.unit_cost),
            'total_cost': str(inventory.total_cost),
            'expiry_date': inventory.expiry_date.isoformat() if inventory.expiry_date else '',
        } for inventory in queryset]
        total_value = sum((inventory.total_cost for inventory in queryset), Decimal('0'))
        return JsonResponse({'code': 0, 'msg': 'success', 'data': {
            'total_value': str(total_value), 'batches': data}})


def inventory_dashboard(request):
    return render(request, 'inventory/dashboard.html')


def cost_adjustment_list(request):
    return render(request, 'inventory/cost_adjustment_list.html')


def accounting_profile(request):
    return render(request, 'inventory/accounting_profile.html')


def alert_list(request):
    return render(request, 'inventory/alert_list.html')


def report_summary(request):
    return render(request, 'inventory/report_summary.html')


def report_transaction(request):
    return render(request, 'inventory/report_transaction.html')
