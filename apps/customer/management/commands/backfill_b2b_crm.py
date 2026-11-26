import json

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.crm.models import CustomerTeamMember, Opportunity
from apps.customer.crm.permissions import exact_legacy_share_ids
from apps.customer.crm.services import create_default_pipeline, create_opportunity
from apps.customer.models import Customer
from apps.department.models import Department


User = get_user_model()


class Command(BaseCommand):
    help = '幂等回填 B2B CRM 客户团队和高意向商机'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--batch-size', type=int, default=500)
        parser.add_argument('--customer-id', type=int)
        parser.add_argument('--report', help='JSON 对账报告输出路径')

    def handle(self, *args, **options):
        if options['batch_size'] <= 0 or options['batch_size'] > 5000:
            raise CommandError('batch-size 必须在 1 到 5000 之间')
        customers = Customer.objects.filter(delete_time=0).order_by('id')
        if options['customer_id']:
            customers = customers.filter(id=options['customer_id'])
        customer_ids = list(customers.values_list('id', flat=True))
        report = {
            'dry_run': options['dry_run'], 'customers_scanned': len(customer_ids),
            'team_members_created': 0, 'opportunities_created': 0, 'anomalies': [],
        }
        pipeline = None if options['dry_run'] else create_default_pipeline()
        stage = None if pipeline is None else pipeline.stages.filter(
            deleted_at__isnull=True, stage_type='open'
        ).order_by('sort_order', 'id').first()
        for offset in range(0, len(customer_ids), options['batch_size']):
            for customer in Customer.objects.filter(id__in=customer_ids[offset:offset + options['batch_size']]).order_by('id'):
                self._backfill_customer(customer, report, pipeline, stage, dry_run=options['dry_run'])
        if options['report']:
            with open(options['report'], 'w', encoding='utf-8') as output:
                json.dump(report, output, ensure_ascii=False, indent=2)
        self.stdout.write(json.dumps(report, ensure_ascii=False))

    def _backfill_customer(self, customer, report, pipeline, stage, *, dry_run):
        user_ids = set(exact_legacy_share_ids(customer.share_ids))
        if customer.belong_uid:
            user_ids.add(customer.belong_uid)
        users = {user.id: user for user in User.objects.filter(id__in=user_ids)}
        missing = sorted(user_ids - set(users))
        if missing:
            report['anomalies'].append({'customer_id': customer.id, 'missing_user_ids': missing})
        for user_id, user in users.items():
            exists = CustomerTeamMember.active.filter(customer=customer, user=user).exists()
            if not exists:
                report['team_members_created'] += 1
                if not dry_run:
                    CustomerTeamMember.objects.create(
                        customer=customer, user=user,
                        role='owner' if user_id == customer.belong_uid else 'observer',
                        can_edit=user_id == customer.belong_uid,
                    )
        if customer.intent_status <= 0 or Opportunity.active.filter(customer=customer).exists():
            return
        owner = users.get(customer.belong_uid)
        if owner is None:
            report['anomalies'].append({'customer_id': customer.id, 'reason': '高意向客户缺少有效负责人'})
            return
        report['opportunities_created'] += 1
        if not dry_run:
            department = Department.objects.filter(pk=customer.belong_did, status=1).first()
            create_opportunity(
                customer=customer, pipeline=pipeline, stage=stage, owner=owner,
                department=department, name=f'{customer.name}历史意向商机', actor=owner,
            )
