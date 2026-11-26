from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.contract.models import SupplierFrameworkContract, framework_expiry_cutoff
from apps.message.services import MessageService


class Command(BaseCommand):
    help = '向经办人及物流经理发送两个月内到期或已过期的物流框架合同提醒'

    def handle(self, *args, **options):
        today = timezone.localdate() if settings.USE_TZ else timezone.now().date()
        contracts = SupplierFrameworkContract.objects.filter(
            status=SupplierFrameworkContract.STATUS_APPROVED,
            end_date__lte=framework_expiry_cutoff(today),
        ).values_list('pk', flat=True)
        managers = list(get_user_model().objects.filter(
            groups__name='物流经理', is_active=True, status=1,
        ).values_list('id', flat=True).distinct())
        sent = 0
        for contract_id in list(contracts):
            with transaction.atomic():
                contract = SupplierFrameworkContract.objects.select_for_update().get(pk=contract_id)
                if contract.status != 'approved':
                    continue
                last_sent = contract.expiry_reminded_at
                if last_sent and (timezone.localtime(last_sent).date() if timezone.is_aware(last_sent) else last_sent.date()) == today:
                    continue
                user_ids = set(get_user_model().objects.filter(pk__in=set(managers) | {contract.owner_id}, is_active=True, status=1).values_list('pk', flat=True))
                state = '已到期' if contract.end_date <= today else '即将到期'
                message = MessageService.send_notification(
                    title=f'物流框架合同{state}：{contract.name}',
                    content=f'{contract.supplier.name}的{contract.get_contract_type_display()}“{contract.name}”到期日期为{contract.end_date:%Y-%m-%d}，请及时续签或更新。',
                    category_code='system', user_ids=user_ids, priority=3,
                    related_object_type='supplier_framework_contract', related_object_id=contract.id,
                    action_url='/contract/supplier/framework-contracts/',
                )
                if message:
                    contract.expiry_reminded_at = timezone.now()
                    contract.save(update_fields=['expiry_reminded_at', 'updated_at'])
                    sent += 1
        self.stdout.write(self.style.SUCCESS(f'已处理 {sent} 份到期提醒'))
