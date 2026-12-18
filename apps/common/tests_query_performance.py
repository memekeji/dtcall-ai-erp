from datetime import date

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.common.services import DataSyncService
from apps.common.test_data_context import test_data_generation
from apps.customer.models import Customer, CustomerContract
from apps.project.models import Project


User = get_user_model()


class DataRepairQueryCountTests(TestCase):
    def test_project_contract_status_repair_reads_are_constant_per_batch(self):
        owner = User.objects.create_user(username='repair-query-owner')
        projects, contracts = [], []
        with test_data_generation():
            for index in range(8):
                customer = Customer.objects.create(name=f'repair-customer-{index}', belong_uid=owner.pk)
                contracts.append(CustomerContract.objects.create(
                    customer=customer, contract_number=f'REPAIR-{index}', name='测试合同',
                    amount=10, sign_date=date(2026, 1, 1), status='pending', create_user=owner,
                ))
                projects.append(Project.objects.create(
                    name=f'修复项目{index}', code=f'REPAIR-P-{index}', status=1,
                ))
        details = [{
            'project_id': project.pk, 'contract_id': contract.pk,
            'project_status': project.status,
        } for project, contract in zip(projects, contracts)]

        counts = []
        for batch in (details[:2], details):
            with CaptureQueriesContext(connection) as captured:
                result = DataSyncService._fix_inconsistent_project_statuses(batch)
            selects = [query for query in captured.captured_queries
                       if query['sql'].lstrip().upper().startswith('SELECT')]
            self.assertEqual(result['errors'], 0)
            counts.append(len(selects))
        self.assertEqual(counts, [2, 2], counts)
