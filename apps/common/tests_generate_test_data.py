import json
import tempfile
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, override_settings

from apps.common.management.commands.generate_test_data import BUSINESS_APPS, LIMITED_MODELS, Command, PREFIX
from apps.finance.services import FinanceLinkageService
from apps.message.services import ConversationService
from apps.user.auth_backend import clear_user_permission_caches
from apps.user.models.menu import clear_menu_cache_data, clear_module_access_cache_data


class GenerateTestDataTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.TemporaryDirectory(prefix='dtcall-seed-test-')
        cls.addClassCleanup(cls.media.cleanup)
        cls.settings_override = override_settings(MEDIA_ROOT=cls.media.name)
        cls.settings_override.enable()
        cls.addClassCleanup(cls.settings_override.disable)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.command = Command(stdout=StringIO())
        with patch('apps.message.services.ConversationService.sync_system_conversations',
                   wraps=ConversationService.sync_system_conversations) as sync_groups, \
                patch('apps.finance.services.FinanceLinkageService.ensure_customer_order_account',
                      wraps=FinanceLinkageService.ensure_customer_order_account) as ensure_finance, \
                patch('apps.user.auth_backend.clear_user_permission_caches',
                      wraps=clear_user_permission_caches) as clear_user_caches, \
                patch('apps.user.models.menu.clear_menu_cache_data',
                      wraps=clear_menu_cache_data) as clear_menu_cache, \
                patch('apps.user.models.menu.clear_module_access_cache_data',
                      wraps=clear_module_access_cache_data) as clear_module_cache, \
                patch('requests.sessions.Session.request', side_effect=AssertionError('external HTTP request')), \
                patch('httpx.Client.send', side_effect=AssertionError('external HTTP request')), \
                patch('httpx.AsyncClient.send', side_effect=AssertionError('external HTTP request')):
            with cls.captureOnCommitCallbacks(execute=True):
                call_command(cls.command, confirm_test_database=True, as_of=date(2026, 12, 14))
        sync_groups.assert_called_once_with()
        if ensure_finance.call_count != cls.command.count:
            raise AssertionError(
                f'Expected one finance linkage per generated customer order; got {ensure_finance.call_count}'
            )
        clear_user_caches.assert_called_once()
        clear_menu_cache.assert_called_once_with()
        clear_module_cache.assert_called_once_with()
        cls.report = cls.command.coverage_report()

    def test_every_registered_model_and_automatic_relation_has_samples(self):
        expected = {m._meta.label for m in apps.get_models() if m._meta.app_label in BUSINESS_APPS}
        self.assertEqual(set(self.report['models']) & expected, expected)
        self.assertEqual(self.report['uncovered'], [])
        for name, entry in self.report['models'].items():
            with self.subTest(model=name):
                self.assertGreaterEqual(entry['scenario_count'], 1 if name in LIMITED_MODELS else 60)
        for table, count in self.report['through_tables'].items():
            with self.subTest(table=table):
                self.assertGreaterEqual(count, 60)
        connection.check_constraints()

    def test_repeat_run_preserves_counts_and_existing_business_records(self):
        outsider = apps.get_model('customer.Customer').objects.create(name='existing-not-seed-customer', remark='keep')
        models = list(apps.get_models(include_auto_created=True))
        before = {m._meta.label: m.objects.count() for m in models}
        call_command('generate_test_data', confirm_test_database=True, as_of=date(2026, 12, 14), stdout=StringIO())
        after = {m._meta.label: m.objects.count() for m in models}
        self.assertEqual(before, after)
        outsider.refresh_from_db()
        self.assertEqual(outsider.remark, 'keep')
        self.assertFalse(apps.get_model('customer.Contact').objects.filter(customer=outsider).exists())

    def test_financial_inventory_and_workforce_relationships_are_consistent(self):
        for quote in apps.get_model('crm.Quote').objects.filter(quote_number__startswith=PREFIX):
            self.assertEqual(quote.total_amount, quote.calculated_total)
            self.assertEqual(quote.customer_id, quote.opportunity.customer_id)
        for inventory in apps.get_model('inventory.Inventory').objects.filter(batch_number__startswith=PREFIX):
            self.assertEqual(inventory.total_cost, inventory.quantity * inventory.unit_cost)
            self.assertEqual(inventory.available_quantity, inventory.quantity - inventory.locked_quantity)
        for payslip in apps.get_model('payroll.Payslip').objects.filter(employee__username__startswith='dtcall_demo_'):
            self.assertEqual(payslip.net_salary, payslip.gross_salary - Decimal('1600'))
            self.assertTrue(payslip.linked_approvals.exists())
        for employee in apps.get_model('user.EmployeeFile').objects.filter(employee__username__startswith='dtcall_demo_'):
            self.assertIn(employee.gender, ('male', 'female'))
            self.assertEqual(employee.education, 'bachelor')
            self.assertTrue(employee.emergency_contact)
        for voucher in apps.get_model('finance.LedgerVoucher').objects.filter(voucher_no__startswith=PREFIX):
            self.assertEqual(voucher.debit_amount, voucher.credit_amount)
        for allocation in apps.get_model('inventory.CargoAllocation').objects.filter(allocation_id__startswith=PREFIX):
            self.assertEqual(allocation.sales_order_item.item_id, allocation.stock_in_item.item_id)
            self.assertLessEqual(allocation.quantity, allocation.stock_in_item.quantity)

    def test_external_jobs_and_credentials_are_inert(self):
        self.assertFalse(apps.get_model('ai.AIModelConfig').objects.filter(name__startswith=PREFIX, is_active=True).exists())
        self.assertFalse(apps.get_model('production.DataSource').objects.filter(code__startswith=PREFIX, is_active=True).exists())
        self.assertFalse(apps.get_model('system.ServiceConfiguration').objects.filter(name__startswith=PREFIX, is_enabled=True).exists())
        self.assertFalse(apps.get_model('system.BackupPolicy').objects.filter(name__startswith=PREFIX, is_active=True).exists())
        self.assertFalse(apps.get_model('marketing.OutreachTask').objects.filter(idempotency_key__startswith=PREFIX).exclude(status='suppressed').exists())
        self.assertFalse(apps.get_model('marketing.ChannelWebhookEvent').objects.filter(provider_event_id__startswith=PREFIX, signature_verified=True).exists())
        for user in apps.get_model('user.Admin').objects.filter(username__startswith='dtcall_demo_'):
            self.assertFalse(user.has_usable_password())
            self.assertFalse(user.is_superuser)
        state = json.loads(apps.get_model('system.DeploymentRecord').objects.get(pk=1).state)
        self.assertIsNone(state['license'])

    def test_real_files_match_records(self):
        for file in apps.get_model('disk.DiskFile').objects.filter(name__startswith=PREFIX):
            path = Path(self.media.name) / file.file_path
            self.assertTrue(path.is_file())
            self.assertEqual(path.stat().st_size, file.file_size)
        from PyPDF2 import PdfReader
        resume = apps.get_model('hrbp.ResumeSubmission').objects.filter(file_path__contains=PREFIX).first()
        reader = PdfReader(str(Path(self.media.name) / resume.file_path))
        self.assertEqual(len(reader.pages), 1)
        self.assertIn('Synthetic candidate', reader.pages[0].extract_text())

    def test_failure_rolls_back_rows_and_removes_only_new_files(self):
        files_before = set(Path(self.media.name).rglob('*'))
        command = Command(stdout=StringIO())
        def fail_after_creating_files():
            command.file('rollback-test.txt', b'new temporary sample')
            raise ValueError('forced seed failure')
        with patch.object(command, 'customers', new=fail_after_creating_files):
            with self.assertRaisesMessage(CommandError, 'forced seed failure'):
                call_command(command, data_count=61, confirm_test_database=True, as_of=date(2026, 12, 14))
        self.assertFalse(apps.get_model('user.Admin').objects.filter(username='dtcall_demo_0061').exists())
        self.assertEqual(set(Path(self.media.name).rglob('*')), files_before)

    def test_more_than_500_is_accepted_before_execution_and_invalid_counts_are_rejected(self):
        command = Command(stdout=StringIO())
        def entered_generator():
            raise ValueError('entered generator')
        with patch.object(command, 'foundation', new=entered_generator):
            with self.assertRaisesMessage(CommandError, 'entered generator'):
                call_command(command, data_count=501, confirm_test_database=True)
        for options in ({'data_count': 59}, {'data_count': 60, 'user_count': 0},
                        {'data_count': 61, 'user_count': 60}):
            with self.subTest(options=options), self.assertRaises(CommandError):
                call_command('generate_test_data', confirm_test_database=True, stdout=StringIO(), **options)

    def test_confirmation_clear_and_report_path_guards_precede_writes(self):
        for options in ({}, {'clear': True}, {'confirm_test_database': True, 'report_file': Path('database.sqlite3')}):
            with self.subTest(options=options), self.assertRaises(CommandError):
                call_command('generate_test_data', stdout=StringIO(), **options)
