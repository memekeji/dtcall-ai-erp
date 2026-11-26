from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from apps.crm.models import CustomerTeamMember, Opportunity
from apps.customer.models import Customer


User = get_user_model()


class CRMMigrationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='backfill-owner', password='password')
        self.shared = User.objects.create_user(username='backfill-shared', password='password')
        self.customer = Customer.objects.create(
            name='历史高意向客户', belong_uid=self.owner.id,
            share_ids=f'{self.shared.id},999999', intent_status=1,
        )

    def run_command(self, *args):
        output = StringIO()
        call_command('backfill_b2b_crm', *args, stdout=output)
        return output.getvalue()

    def test_dry_run_reports_without_writes_then_execution_is_idempotent(self):
        preview = self.run_command('--dry-run')
        self.assertIn('999999', preview)
        self.assertEqual(CustomerTeamMember.objects.count(), 0)
        self.assertEqual(Opportunity.objects.count(), 0)

        self.run_command()
        self.assertEqual(CustomerTeamMember.active.filter(customer=self.customer).count(), 2)
        self.assertEqual(Opportunity.active.filter(customer=self.customer).count(), 1)
        self.run_command()
        self.assertEqual(CustomerTeamMember.active.filter(customer=self.customer).count(), 2)
        self.assertEqual(Opportunity.active.filter(customer=self.customer).count(), 1)

    def test_crm_menu_ids_and_routes_are_stable(self):
        from apps.system.menu_config import system_menus
        expected = {
            12530: '/customer/crm/workbench/', 12531: '/customer/crm/leads/',
            12532: '/customer/crm/opportunities/', 12533: '/customer/crm/activities-tasks/',
            12534: '/customer/crm/quotes/', 12535: '/customer/crm/dashboard/',
            12536: '/customer/crm/forecast/',
        }
        self.assertEqual({menu_id: system_menus[menu_id]['src'] for menu_id in expected}, expected)
