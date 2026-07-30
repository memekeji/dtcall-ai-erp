import csv
import io

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.test.client import RequestFactory

from apps.customer.models import Contact, Customer


User = get_user_model()


class CRMSecureExportTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = User.objects.create_user(username='export-owner', password='password')
        self.other = User.objects.create_user(username='export-other', password='password')
        self.admin = User.objects.create_superuser(
            username='export-admin', password='password', email='admin@example.com'
        )
        self.customer = Customer.objects.create(
            name='导出可见客户', belong_uid=self.owner.id, tax_num='91310000123456789X',
            tax_mobile='13800138000', tax_banksn='6222021234567890123',
        )
        Contact.objects.create(
            customer=self.customer, contact_person='采购负责人',
            phone='13900139000', email='buyer@example.com', is_primary=True,
        )
        self.hidden = Customer.objects.create(
            name='导出隐藏客户', belong_uid=self.other.id, tax_num='HIDDEN-TAX-NO'
        )

    def test_masking_preserves_useful_shape_without_revealing_values(self):
        from apps.customer.crm.secure_export import serialize_customer_export_row

        row = serialize_customer_export_row(self.customer, reveal_sensitive=False)

        self.assertEqual(row['tax_mobile'], '138****8000')
        self.assertEqual(row['contact_phone'], '139****9000')
        self.assertEqual(row['contact_email'], 'b***r@example.com')
        self.assertEqual(row['tax_num'], '9131**********789X')
        self.assertEqual(row['bank_account'], '6222***********0123')

    def test_export_uses_customer_scope_and_records_append_only_audit(self):
        from apps.customer.crm.secure_export import export_customers_csv
        from apps.crm.models import DataExportAudit

        content, audit = export_customers_csv(
            user=self.owner, purpose='季度客户核对', request_id='export-request-001'
        )
        rows = list(csv.DictReader(io.StringIO(content)))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['customer_name'], self.customer.name)
        self.assertNotIn(self.hidden.name, content)
        self.assertNotIn('91310000123456789X', content)
        self.assertEqual(audit.row_count, 1)
        self.assertTrue(audit.masked)
        self.assertEqual(audit.purpose, '季度客户核对')
        self.assertEqual(DataExportAudit.objects.count(), 1)

    def test_sensitive_export_requires_explicit_privilege_and_is_audited(self):
        from apps.customer.crm.secure_export import export_customers_csv

        with self.assertRaises(PermissionDenied):
            export_customers_csv(
                user=self.owner, purpose='无权明文导出', reveal_sensitive=True
            )

        content, audit = export_customers_csv(
            user=self.admin, purpose='法务尽调', reveal_sensitive=True
        )

        self.assertIn('91310000123456789X', content)
        self.assertFalse(audit.masked)
        self.assertEqual(audit.sensitivity, 'sensitive')

