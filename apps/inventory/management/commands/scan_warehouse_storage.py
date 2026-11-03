from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Min, Q
from django.utils import timezone

from apps.inventory.models import Inventory, InventoryAlert, StockInItem, WarehouseFeeRule
from apps.message.services import MessageService


class Command(BaseCommand):
    help = '扫描库存批次免堆期及仓储超期风险并通知负责人'

    def add_arguments(self, parser):
        parser.add_argument('--warning-days', type=int, default=3)
        parser.add_argument('--as-of', help='测试或补扫日期，格式 YYYY-MM-DD')

    def handle(self, *args, **options):
        warning_days = options['warning_days']
        if warning_days < 0:
            self.stderr.write(self.style.ERROR('--warning-days 不能小于 0'))
            return
        today = (
            timezone.datetime.strptime(options['as_of'], '%Y-%m-%d').date()
            if options['as_of'] else
            timezone.localdate() if settings.USE_TZ else timezone.now().date()
        )
        arrivals = {
            (row['item_id'], row['stock_in__warehouse_id'], row['batch_number']): row['first_received']
            for row in StockInItem.objects.filter(
                stock_in__status=3,
                stock_in__stock_time__isnull=False,
            ).values('item_id', 'stock_in__warehouse_id', 'batch_number').annotate(
                first_received=Min('stock_in__stock_time'),
            )
        }
        alerts_created = notifications_sent = 0
        for inventory in Inventory.objects.filter(quantity__gt=0).select_related('item', 'warehouse').iterator():
            arrival = arrivals.get((inventory.item_id, inventory.warehouse_id, inventory.batch_number))
            if not arrival:
                continue
            received_date = timezone.localtime(arrival).date() if timezone.is_aware(arrival) else arrival.date()
            rule = WarehouseFeeRule.objects.filter(
                warehouse_id=inventory.warehouse_id,
                fee_type='storage',
                is_active=True,
                effective_from__lte=today,
            ).filter(
                Q(effective_to__isnull=True) | Q(effective_to__gte=today),
            ).order_by('-effective_from').first()
            if not rule:
                continue
            charge_start = received_date + timedelta(days=rule.free_days)
            warning_start = charge_start - timedelta(days=warning_days)
            if today < warning_start:
                continue
            overdue = today >= charge_start
            billable_days = max((today - received_date).days + 1 - rule.free_days, 0)
            estimate = (inventory.quantity * rule.unit_price * billable_days).quantize(Decimal('0.01'))
            message = (
                f'{inventory.warehouse.name}批次 {inventory.batch_number or "未标记"} '
                f'免堆期于 {charge_start:%Y-%m-%d} 结束；当前库存 {inventory.quantity}，'
                f'截至 {today:%Y-%m-%d} 预计仓储费 {estimate} 元。'
            )
            alert, created = InventoryAlert.objects.get_or_create(
                item=inventory.item,
                warehouse=inventory.warehouse,
                batch_number=inventory.batch_number,
                alert_type='storage_overdue',
                defaults={
                    'current_quantity': inventory.quantity,
                    'threshold_value': estimate,
                    'message': message,
                },
            )
            if created:
                alerts_created += 1
            elif alert.status != 1:
                continue
            else:
                alert.current_quantity = inventory.quantity
                alert.threshold_value = estimate
                alert.message = message
                alert.save(update_fields=['current_quantity', 'threshold_value', 'message'])

            from apps.message.models import Message
            reminder_title = '仓储费用已超期' if overdue else '仓储免堆期预警'
            if Message.objects.filter(
                related_object_type='inventory_alert', related_object_id=alert.id,
                title=reminder_title,
            ).exists():
                continue

            recipient_ids = set()
            if inventory.warehouse.manager_id:
                recipient_ids.add(inventory.warehouse.manager_id)
            recipient_ids.update(get_user_model().objects.filter(
                groups__name__in=['物流经理', '物流', '商务', '业务经理'],
                is_active=True,
                status=1,
            ).values_list('id', flat=True))
            if recipient_ids and MessageService.send_notification(
                title=reminder_title,
                content=message,
                category_code='system',
                user_ids=recipient_ids,
                priority=3,
                related_object_type='inventory_alert',
                related_object_id=alert.id,
                action_url='/inventory/alert/',
            ):
                notifications_sent += 1

        self.stdout.write(self.style.SUCCESS(
            f'已创建 {alerts_created} 条仓储预警，发送 {notifications_sent} 条通知'
        ))
