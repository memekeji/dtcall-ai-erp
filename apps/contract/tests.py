import shutil
import tempfile
import json
import io
import zipfile
import unittest

try:
    import fitz
except ImportError:  # pragma: no cover - optional test dependency
    fitz = None

from django.core.files.uploadedfile import SimpleUploadedFile
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import RequestFactory
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.contract.models import (
    Contract,
    ContractCate,
    ContractAIReview,
    ContractLegalConsultRecord,
    Product,
    ProductCategory,
    PurchaseCategory,
    Purchase,
    PurchaseItem,
    Service,
    Supplier,
    ServiceCategory,
    SupplierFrameworkContract,
    SupplierFrameworkContractRevision,
)
from apps.contract.forms import (
    PurchaseCategoryForm,
    PurchaseItemForm,
    ServiceForm,
    SupplierForm,
)
from apps.contract.views import (
    PurchaseCategorySerializer,
    PurchaseItemSerializer,
    ServiceSerializer,
    SupplierSerializer,
)
from apps.contract.ai_review_views import (
    ai_review_page,
    ai_review_history_page,
    ai_contract_file_parse_api,
    ai_contract_review_api,
    ai_contract_review_preview_api,
    ai_contract_review_detail_api,
    ai_contract_review_status_api,
    ai_contract_review_history_api,
    ai_contract_quick_review_api,
    ai_legal_consultation_api,
    ai_legal_consultation_history_api,
)
from apps.contract.contract_review_service import ContractReviewService, parse_contract_file
from apps.user.models import Admin
from apps.customer.models import Customer
from unittest.mock import patch


TEST_MEDIA_ROOT = tempfile.mkdtemp()
TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT, MIDDLEWARE=TEST_MIDDLEWARE)
class ContractScanUploadTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.user = Admin.objects.create_user(
            username='contract-user',
            email='contract@example.com',
            password='password123'
        )
        self.client.force_login(self.user, backend='apps.user.auth_backend.AdminAuthBackend')
        session = self.client.session
        session['admin_id'] = self.user.id
        session['admin_name'] = self.user.name or self.user.username
        session['admin_username'] = self.user.username
        session.save()
        customer_names = {
            100: '测试客户', 101: '新客户', 102: '测试客户B', 103: '测试客户C',
            104: '测试客户D', 105: '测试客户E', 106: '测试客户F', 109: '测试客户I',
            110: '测试客户J',
        }
        for customer_id, name in customer_names.items():
            Customer.objects.create(id=customer_id, name=name, belong_uid=self.user.id)
        self.factory = RequestFactory()

    def test_sales_contract_upload_saves_scan_file(self):
        scan_file = SimpleUploadedFile(
            'signed-contract.pdf',
            b'%PDF-1.4 signed contract scan',
            content_type='application/pdf'
        )

        response = self.client.post(reverse('contract:contract_sales_add'), {
            'code': 'HT-20260613-001',
            'name': '测试扫描件合同',
            'cate_id': '1',
            'types': '1',
            'customer_id': '100',
            'customer': '测试客户',
            'cost': '1200.00',
            'sign_time': '2026-06-13 09:00:00',
            'start_time': '2026-06-13 09:00:00',
            'end_time': '2026-07-13 09:00:00',
            'scan_file': scan_file,
        })

        self.assertEqual(response.json()['code'], 0)
        contract = Contract.objects.get(code='HT-20260613-001')
        self.assertTrue(contract.scan_file.name.startswith('contract_scans/'))
        with contract.scan_file.open('rb') as saved_file:
            self.assertEqual(saved_file.read(), b'%PDF-1.4 signed contract scan')

    def test_sales_contract_add_submit_button_is_inside_form(self):
        response = self.client.get(reverse('contract:contract_sales_add'))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        form_start = html.index('<form class="layui-form"')
        form_end = html.index('</form>', form_start)
        submit_button = html.index('lay-submit lay-filter="contractForm"', form_start)

        self.assertLess(submit_button, form_end)

    def test_purchase_contract_due_date_is_saved_and_editable(self):
        category = ContractCate.objects.create(title='采购合同类别')
        response = self.client.post(reverse('contract:contract_purchase_add'), {
            'code': 'PO-CONT-20261030-001',
            'name': '付款约定采购合同',
            'cate_id': str(category.id),
            'types': '0',
            'amount': '1200.00',
            'sign_time': '2026-10-01',
            'payment_due_date': '2026-11-15',
            'start_time': '2026-10-01',
            'end_time': '2026-12-01',
        })
        self.assertEqual(response.json()['code'], 0)
        purchase = Purchase.objects.get(code='PO-CONT-20261030-001')
        self.assertEqual(purchase.payment_due_date.isoformat(), '2026-11-15')

        edit = self.client.get(reverse('contract:contract_purchase_edit', args=[purchase.id]))
        self.assertContains(edit, 'name="payment_due_date"')
        self.assertContains(edit, '2026-11-15')

    def test_sales_contract_add_accepts_category_id_alias(self):
        response = self.client.post(reverse('contract:contract_sales_add'), {
            'code': 'HT-20260716-ALIAS-001',
            'name': '分类别名合同',
            'category_id': '12',
            'types': '1',
            'customer_id': '100',
            'customer': '测试客户',
            'cost': '1200.00',
            'sign_time': '2026-07-16 09:00:00',
            'start_time': '2026-07-16 09:00:00',
            'end_time': '2026-08-16 09:00:00',
        })

        self.assertEqual(response.json()['code'], 0)
        contract = Contract.objects.get(code='HT-20260716-ALIAS-001')
        self.assertEqual(contract.cate_id, 12)

    def test_sales_contract_update_page_prefills_editable_contract(self):
        contract = Contract.objects.create(
            code='HT-20260810-EDIT-001',
            name='待编辑销售合同',
            customer='测试客户',
            customer_id=100,
            subject_id='杭州示例科技有限公司',
            contact_name='王经理',
            cost='1200.00',
            sign_time=1786323600,
            start_time=1786323600,
            end_time=1789002000,
            admin_id=self.user.id,
        )

        response = self.client.get(
            reverse('contract:contract_sales_update', args=[contract.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '编辑销售合同')
        self.assertContains(response, 'HT-20260810-EDIT-001')
        self.assertContains(response, '待编辑销售合同')
        self.assertContains(response, '王经理')
        self.assertContains(response, '杭州示例科技有限公司')

    def test_sales_contract_update_accepts_form_data_and_scan_file(self):
        contract = Contract.objects.create(
            code='HT-20260810-UPDATE-001',
            name='更新前合同',
            customer='原客户',
            customer_id=100,
            cost='1200.00',
            sign_time=1786323600,
            start_time=1786323600,
            end_time=1789002000,
            admin_id=self.user.id,
        )
        scan_file = SimpleUploadedFile(
            'updated-contract.pdf',
            b'%PDF-1.4 updated contract scan',
            content_type='application/pdf',
        )

        response = self.client.post(
            reverse('contract:contract_sales_update', args=[contract.id]),
            {
                'code': 'HT-20260810-UPDATE-002',
                'name': '更新后合同',
                'customer_id': '101',
                'customer': '新客户',
                'contact_name': '李经理',
                'cost': '2500.50',
                'sign_time': '2026-08-10 09:00:00',
                'start_time': '2026-08-10 09:00:00',
                'end_time': '2026-09-10 09:00:00',
                'scan_file': scan_file,
            },
        )

        self.assertEqual(response.json()['code'], 0)
        contract.refresh_from_db()
        self.assertEqual(contract.code, 'HT-20260810-UPDATE-002')
        self.assertEqual(contract.name, '更新后合同')
        self.assertEqual(contract.customer, '新客户')
        self.assertEqual(contract.contact_name, '李经理')
        self.assertEqual(str(contract.cost), '2500.50')
        self.assertTrue(contract.scan_file.name.startswith('contract_scans/'))

    def test_sales_contract_scan_upload_saves_selected_file(self):
        contract = Contract.objects.create(
            code='HT-20260810-SCAN-001',
            name='扫描件上传合同',
            customer='测试客户',
            customer_id=100,
            cost='1200.00',
            sign_time=1786323600,
            start_time=1786323600,
            end_time=1789002000,
            admin_id=self.user.id,
        )

        response = self.client.post(
            reverse('contract:contract_sales_scan_upload', args=[contract.id]),
            {
                'scan_file': SimpleUploadedFile(
                    'contract-scan.png', b'png scan content', content_type='image/png'
                )
            },
        )

        self.assertEqual(response.json()['code'], 0)
        contract.refresh_from_db()
        self.assertTrue(contract.scan_file.name.startswith('contract_scans/'))

    @patch('apps.contract.ai_review_views.parse_contract_file')
    def test_ai_contract_file_parse_api_returns_form_data_for_autofill(self, mock_parse_contract_file):
        mock_parse_contract_file.return_value = {
            'text': (
                '软件服务合同\n合同编号：HT-20260810-OCR-001\n'
                '甲方：杭州示例科技有限公司\n乙方：深圳测试客户有限公司\n'
                '合同金额：人民币128000元\n签订时间：2026年8月10日\n'
                '服务期限自2026年8月11日至2027年8月10日'
            ),
            'parse_method': 'image_ocr',
            'ocr_used': True,
            'accuracy_notice': '请人工复核',
        }

        response = self.client.post(
            reverse('contract:ai_contract_file_parse'),
            {
                'file': SimpleUploadedFile(
                    'contract-scan.png', b'png scan content', content_type='image/png'
                )
            },
        )

        self.assertEqual(response.json()['code'], 0)
        form_data = response.json()['data']['form_data']
        self.assertEqual(form_data['code'], 'HT-20260810-OCR-001')
        self.assertEqual(form_data['name'], '软件服务合同')
        self.assertEqual(form_data['customer'], '深圳测试客户有限公司')
        self.assertEqual(form_data['subject_id'], '杭州示例科技有限公司')
        self.assertEqual(form_data['cost'], '128000.00')
        self.assertEqual(form_data['sign_time'], '2026-08-10 00:00:00')
        self.assertEqual(form_data['start_time'], '2026-08-11 00:00:00')
        self.assertEqual(form_data['end_time'], '2027-08-10 00:00:00')

    @patch('apps.contract.contract_review_service.AIAnalysisTool')
    def test_parse_contract_image_uses_visual_ocr(self, mock_analysis_tool):
        from PIL import Image

        image = Image.new('RGB', (40, 20), color='white')
        image_buffer = io.BytesIO()
        image.save(image_buffer, format='PNG')
        mock_analysis_tool.return_value.ai_client.provider = 'openai'
        mock_analysis_tool.return_value.ai_client.chat_completion.return_value = '图片合同 OCR 正文'

        result = parse_contract_file(
            SimpleUploadedFile(
                'contract-scan.png', image_buffer.getvalue(), content_type='image/png'
            ),
            include_meta=True,
        )

        self.assertEqual(result['text'], '图片合同 OCR 正文')
        self.assertEqual(result['parse_method'], 'image_ocr')
        self.assertTrue(result['ocr_used'])
        self.assertIn('人工复核', result['accuracy_notice'])

    def test_service_form_uses_ajax_submit_in_popup(self):
        response = self.client.get(reverse('contract:service_add'))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn("form.on('submit'", html)
        self.assertIn('$.ajax', html)
        self.assertIn('return false;', html)
        self.assertNotIn('return true;', html)

    def test_purchase_category_form_uses_ajax_submit_in_popup(self):
        response = self.client.get(reverse('contract:purchase_category_add'))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn("form.on('submit'", html)
        self.assertIn('$.ajax', html)
        self.assertIn('return false;', html)
        self.assertNotIn('return true;', html)

    def test_service_category_management_and_service_form_are_connected(self):
        category_response = self.client.post(
            reverse('contract:service_category_add'),
            {
                'name': '技术服务',
                'code': 'SERVICE-TECH',
                'parent': '',
                'description': '',
                'sort_order': '0',
                'is_active': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(category_response.status_code, 200)
        self.assertEqual(category_response.json()['code'], 0)
        category = ServiceCategory.objects.get(code='SERVICE-TECH')

        management_response = self.client.get(reverse('contract:service_category_list'))
        self.assertEqual(management_response.status_code, 200)
        self.assertContains(management_response, '服务分类管理')

        service_response = self.client.get(reverse('contract:service_add'))
        self.assertEqual(service_response.status_code, 200)
        self.assertContains(service_response, f'value="{category.id}">技术服务</option>')

    def test_purchase_category_add_prefills_editable_automatic_code(self):
        response = self.client.get(reverse('contract:purchase_category_add'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="PURC-CAT-')
        self.assertNotContains(response, 'name="code" required')

    def test_purchase_category_code_is_generated_and_custom_code_is_preserved(self):
        response = self.client.post(
            reverse('contract:purchase_category_add'),
            {'name': '办公用品', 'code': '', 'parent': '', 'sort_order': '0', 'is_active': 'on'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.json()['code'], 0)
        category = PurchaseCategory.objects.get(name='办公用品')
        self.assertRegex(category.code, r'^PURC-CAT-\d{8}-[0-9A-F]{12}$')

        custom = PurchaseCategory.objects.create(name='定制分类', code='PURCHASE-CUSTOM')
        self.assertEqual(custom.code, 'PURCHASE-CUSTOM')

    def test_purchase_item_form_reads_active_purchase_categories(self):
        category = PurchaseCategory.objects.create(name='生产物料', code='PURCHASE-MATERIAL')
        form = PurchaseItemForm()

        self.assertIn(category, form.fields['category'].queryset)

    def test_four_basic_data_forms_allow_server_generated_codes(self):
        for form_class in (PurchaseCategoryForm, PurchaseItemForm, SupplierForm, ServiceForm):
            form = form_class()
            self.assertFalse(form.fields['code'].required, form_class.__name__)
            self.assertTrue(form.initial['code'], form_class.__name__)

    def test_new_supplier_requires_license_payment_logistics_and_route(self):
        form = SupplierForm(data={
            'name': '准入供应商', 'code': '', 'contact_person': '联系人',
            'contact_phone': '13800000000',
        })

        self.assertFalse(form.is_valid())
        self.assertEqual(
            set(form.errors),
            {'license_file', 'payment_method', 'preferred_logistics', 'preferred_routes'},
        )
        existing = Supplier.objects.create(
            name='历史供应商', contact_person='联系人', contact_phone='13900000000',
        )
        edit_form = SupplierForm(instance=existing)
        self.assertFalse(edit_form.fields['license_file'].required)
        self.assertFalse(edit_form.fields['payment_method'].required)

    def test_supplier_framework_contract_requires_real_dates_and_valid_range(self):
        from apps.contract.forms import SupplierFrameworkContractForm
        supplier = Supplier.objects.create(name='框架供应商', contact_person='联系人', contact_phone='13800000000')
        form = SupplierFrameworkContractForm(data={
            'supplier': supplier.pk, 'contract_type': 'our', 'name': '年度协议',
            'start_date': '2026-12-01', 'end_date': '2026-11-30',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('end_date', form.errors)

    def test_framework_contract_revision_is_parsed_and_only_logistics_manager_can_approve(self):
        from django.contrib.auth.models import Group
        from apps.approval.models import Approval
        from apps.approval.services.default_flows import ensure_default_flows
        supplier = Supplier.objects.create(name='协议供应商', contact_person='联系人', contact_phone='13800000000')
        contract = SupplierFrameworkContract.objects.create(
            supplier=supplier, contract_type='agent', name='年度代理协议', owner=self.user,
            start_date='2026-01-01', end_date='2027-01-01',
        )
        upload = SimpleUploadedFile('agreement.txt', '服务期限至：2027-01-01'.encode(), content_type='text/plain')
        response = self.client.post(reverse('contract:supplier_framework_contract_revision', args=[contract.pk]), {'change_notes': '调整线路价格', 'file': upload})
        self.assertEqual(response.status_code, 200)
        revision = contract.revisions.get(version=1)
        self.assertIn('2027-01-01', revision.content)

        flow = ensure_default_flows()['logistics_supplier_contract']
        step = flow.steps.order_by('step_order').first()
        step.step_type = 'specific_user'
        step.approver = self.user
        step.save(update_fields=['step_type', 'approver'])
        manager_group = Group.objects.create(name='物流经理')
        self.user.groups.add(manager_group)
        submit = self.client.post(reverse('contract:supplier_framework_contract_approval', args=[contract.pk]), {'action': 'submit'})
        self.assertEqual(submit.json()['code'], 0)
        self.assertTrue(Approval.objects.filter(business_type='logistics_supplier_contract', business_id=contract.pk, status=1).exists())

        final = SimpleUploadedFile('sealed.txt', b'approved and sealed', content_type='text/plain')
        approved = self.client.post(reverse('contract:supplier_framework_contract_approval', args=[contract.pk]), {'action': 'approve', 'comment': '确认通过', 'approved_file': final})
        self.assertEqual(approved.json()['code'], 0)
        contract.refresh_from_db()
        self.assertEqual(contract.status, SupplierFrameworkContract.STATUS_APPROVED)
        download = self.client.get(reverse('contract:supplier_framework_final_download', args=[contract.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b''.join(download.streaming_content), b'approved and sealed')

    def test_framework_expiry_reminder_sends_to_owner_and_manager_once_per_day(self):
        from datetime import timedelta
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from unittest.mock import patch
        from apps.message.models import Message
        supplier = Supplier.objects.create(name='到期供应商', contact_person='联系人', contact_phone='13800000000')
        SupplierFrameworkContract.objects.create(
            supplier=supplier, contract_type='our', name='即将到期协议', owner=self.user,
            status=SupplierFrameworkContract.STATUS_APPROVED,
            start_date='2026-01-01', end_date=timezone.now().date() + timedelta(days=30),
        )
        manager = Admin.objects.create_user(username='logistics-manager', password='password123')
        manager.groups.add(Group.objects.create(name='物流经理'))
        with patch('apps.contract.management.commands.send_supplier_framework_expiry_reminders.timezone.now', return_value=timezone.now()):
            call_command('send_supplier_framework_expiry_reminders')
            call_command('send_supplier_framework_expiry_reminders')
        message = Message.objects.get(related_object_type='supplier_framework_contract')
        self.assertEqual(set(message.user_relations.values_list('user_id', flat=True)), {self.user.pk, manager.pk})

    def test_framework_list_renders_with_naive_datetimes_and_hides_other_owners(self):
        from datetime import date
        supplier = Supplier.objects.create(name='独立供应商', contact_person='联系人', contact_phone='13800000000')
        mine = SupplierFrameworkContract.objects.create(supplier=supplier, name='本人协议', owner=self.user, contract_type='our', end_date=date.today())
        other = Admin.objects.create_user(username='other-framework-owner')
        SupplierFrameworkContract.objects.create(supplier=supplier, name='他人保密协议', owner=other, contract_type='our', end_date=date.today())
        response = self.client.get(reverse('contract:supplier_framework_contracts'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, mine.name)
        self.assertNotContains(response, '他人保密协议')

    def test_framework_missing_manager_cannot_approve_automatically(self):
        from datetime import date
        supplier = Supplier.objects.create(name='无人审批供应商', contact_person='联系人', contact_phone='13800000000')
        contract = SupplierFrameworkContract.objects.create(supplier=supplier, name='无人审批协议', owner=self.user, contract_type='our', start_date=date.today(), end_date=date.today())
        SupplierFrameworkContractRevision.objects.create(contract=contract, version=1, file=SimpleUploadedFile('first.txt', b'first version'), content='first version', change_notes='初始版本', created_by=self.user)
        response = self.client.post(reverse('contract:supplier_framework_contract_approval', args=[contract.pk]), {'action': 'submit'})
        self.assertEqual(response.status_code, 400)
        contract.refresh_from_db()
        self.assertEqual(contract.status, 'draft')
        self.assertIsNone(contract.approval_id)

    def test_framework_new_revision_does_not_reuse_prior_approved_record(self):
        from datetime import date
        from django.contrib.auth.models import Group
        from apps.approval.models import Approval
        self.user.groups.add(Group.objects.create(name='物流经理'))
        supplier = Supplier.objects.create(name='版本供应商', contact_person='联系人', contact_phone='13800000000')
        contract = SupplierFrameworkContract.objects.create(supplier=supplier, name='版本协议', owner=self.user, contract_type='our', start_date=date.today(), end_date=date.today())
        revision_url = reverse('contract:supplier_framework_contract_revision', args=[contract.pk])
        approval_url = reverse('contract:supplier_framework_contract_approval', args=[contract.pk])
        for number in (1, 2):
            result = self.client.post(revision_url, {'file': SimpleUploadedFile('version.txt', f'version {number}'.encode()), 'change_notes': f'第{number}版'})
            self.assertEqual(result.status_code, 200)
            result = self.client.post(approval_url, {'action': 'submit'})
            self.assertEqual(result.status_code, 200)
            contract.refresh_from_db()
            current = Approval.objects.get(pk=contract.approval_id)
            self.assertEqual(current.status, 1)
            if number == 1:
                first_id = current.pk
                result = self.client.post(approval_url, {'action': 'approve', 'comment': '同意', 'approved_file': SimpleUploadedFile('final.pdf', b'%PDF-1.4 approved')})
                self.assertEqual(result.status_code, 200)
            else:
                self.assertNotEqual(first_id, current.pk)
                self.assertEqual(Approval.objects.get(pk=first_id).status, 2)

    def test_supplier_form_upload_persists_license_and_login_downloads_it(self):
        license_file = SimpleUploadedFile('license.pdf', b'%PDF-1.4 license', content_type='application/pdf')
        response = self.client.post(
            reverse('contract:supplier_add'),
            {
                'name': '物流准入供应商', 'code': '', 'contact_person': '联系人',
                'contact_phone': '13800000000', 'payment_method': '月结',
                'preferred_logistics': '海运', 'preferred_routes': '上海-洛杉矶',
                'is_active': 'on', 'license_file': license_file,
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.json()['code'], 0)
        supplier = Supplier.objects.get(name='物流准入供应商')
        self.assertTrue(supplier.license_file.name.startswith('supplier_licenses/'))
        download = self.client.get(reverse('contract:supplier_license', args=[supplier.id]))
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b''.join(download.streaming_content), b'%PDF-1.4 license')

    def test_supplier_license_rejects_unsupported_file_type(self):
        form = SupplierForm(data={
            'name': '格式错误供应商', 'contact_person': '联系人', 'contact_phone': '13800000000',
            'payment_method': '月结', 'preferred_logistics': '海运', 'preferred_routes': '上海-洛杉矶',
        }, files={'license_file': SimpleUploadedFile('license.exe', b'not executable', content_type='application/octet-stream')})

        self.assertFalse(form.is_valid())
        self.assertIn('license_file', form.errors)

    def test_basic_data_models_generate_codes_when_posted_without_code(self):
        category = PurchaseCategory.objects.create(name='耗材')
        supplier = Supplier.objects.create(
            name='测试供应商', contact_person='联系人', contact_phone='13800000000'
        )
        item = PurchaseItem.objects.create(name='打印纸', category=category)
        service = Service.objects.create(name='安装服务')

        self.assertRegex(category.code, r'^PURC-CAT-\d{8}-[0-9A-F]{12}$')
        self.assertRegex(supplier.code, r'^SUP-\d{8}-[0-9A-F]{12}$')
        self.assertRegex(item.code, r'^PURC-ITEM-\d{8}-[0-9A-F]{12}$')
        self.assertRegex(service.code, r'^SV-\d{8}-[0-9A-F]{12}$')

    def test_basic_data_create_views_save_all_four_forms(self):
        category_response = self.client.post(
            reverse('contract:purchase_category_add'),
            {'name': '办公耗材', 'code': 'OFFICE-SUPPLIES', 'parent': '', 'sort_order': '0', 'is_active': 'on'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(category_response.json()['code'], 0)
        category = PurchaseCategory.objects.get(code='OFFICE-SUPPLIES')

        supplier_response = self.client.post(
            reverse('contract:supplier_add'),
            {
                'name': '华东供应商', 'code': '', 'contact_person': '张三',
                'contact_phone': '13800000000', 'contact_email': '', 'address': '',
                'tax_number': '', 'bank_account': '', 'bank_name': '',
                'payment_method': '月结', 'preferred_logistics': '海运',
                'preferred_routes': '上海-洛杉矶', 'credit_level': '',
                'business_scope': '', 'is_active': 'on',
                'license_file': SimpleUploadedFile('license.pdf', b'%PDF-1.4', content_type='application/pdf'),
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(supplier_response.json()['code'], 0)
        supplier = Supplier.objects.get(name='华东供应商')

        item_response = self.client.post(
            reverse('contract:purchase_item_add'),
            {
                'name': 'A4打印纸', 'code': '', 'category': category.id,
                'specification': '80g', 'unit': '包', 'reference_price': '25.50',
                'supplier': supplier.id, 'description': '办公耗材', 'is_active': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(item_response.json()['code'], 0)

        service_response = self.client.post(
            reverse('contract:service_add'),
            {
                'name': '设备安装', 'code': '', 'category': '', 'unit': '次',
                'price': '100.00', 'duration': '1', 'description': '安装服务',
                'requirements': '现场具备电源', 'is_active': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(service_response.json()['code'], 0)
        self.assertTrue(Service.objects.filter(name='设备安装').exists())

    def test_basic_data_edit_views_prefill_existing_values(self):
        category = PurchaseCategory.objects.create(name='编辑分类', code='EDIT-CATEGORY')
        supplier = Supplier.objects.create(
            name='编辑供应商', code='EDIT-SUPPLIER', contact_person='李四', contact_phone='13900000000'
        )
        item = PurchaseItem.objects.create(
            name='编辑采购项目', code='EDIT-ITEM', category=category, supplier=supplier
        )
        service = Service.objects.create(name='编辑服务', code='EDIT-SERVICE')

        for url, expected in (
            (reverse('contract:purchase_category_edit', args=[category.id]), '编辑分类'),
            (reverse('contract:supplier_edit', args=[supplier.id]), '编辑供应商'),
            (reverse('contract:purchase_item_edit', args=[item.id]), '编辑采购项目'),
            (reverse('contract:service_edit', args=[service.id]), '编辑服务'),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, expected)

    def test_basic_data_api_serializers_allow_generated_codes(self):
        category = PurchaseCategory.objects.create(name='接口分类')

        payloads = (
            (PurchaseCategorySerializer, {'name': '接口分类二'}),
            (SupplierSerializer, {
                'name': '接口供应商', 'contact_person': '王五', 'contact_phone': '13700000000',
                'license_file': SimpleUploadedFile('license.pdf', b'%PDF-1.4', content_type='application/pdf'),
                'payment_method': '月结', 'preferred_logistics': '海运', 'preferred_routes': '上海-洛杉矶',
            }),
            (PurchaseItemSerializer, {'name': '接口采购项目', 'category': category.id}),
            (ServiceSerializer, {'name': '接口服务'}),
        )

        for serializer_class, payload in payloads:
            serializer = serializer_class(data=payload)
            self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_product_category_add_prefills_an_automatic_code(self):
        response = self.client.get(reverse('contract:product_category_add'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="PC-')
        self.assertNotContains(response, 'name="code" required')

    def test_product_category_form_serializes_the_native_form_on_submit(self):
        response = self.client.get(reverse('contract:product_category_add'))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn("new FormData(this)", html)
        self.assertIn('processData: false', html)
        self.assertIn('contentType: false', html)
        self.assertNotIn('data: data.field', html)

    def test_product_category_add_generates_code_when_client_submits_blank_value(self):
        response = self.client.post(
            reverse('contract:product_category_add'),
            {
                'name': '云计算代理',
                'code': '',
                'parent': '',
                'description': '云服务产品分类',
                'sort_order': '0',
                'is_active': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        category = ProductCategory.objects.get(name='云计算代理')
        self.assertRegex(category.code, r'^PC-\d{8}-[0-9A-F]{12}$')

    def test_product_category_preserves_user_supplied_code(self):
        category = ProductCategory.objects.create(
            name='指定代码分类', code='CLOUD-AGENT'
        )

        self.assertEqual(category.code, 'CLOUD-AGENT')

    def test_product_category_validation_response_names_the_invalid_field(self):
        response = self.client.post(
            reverse('contract:product_category_add'),
            {
                'name': '超长代码分类',
                'code': 'X' * 51,
                'parent': '',
                'description': '',
                'sort_order': '0',
                'is_active': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()
        self.assertEqual(payload['code'], 1)
        self.assertIn('code', payload['errors'])
        self.assertIn('分类代码：', payload['msg'])

    def test_product_add_prefills_an_editable_automatic_code(self):
        response = self.client.get(reverse('contract:product_add'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="PR-')
        self.assertContains(response, '自动生成，可修改')
        self.assertNotContains(response, 'name="code" required')

    def test_product_add_generates_code_and_saves_all_fields(self):
        category = ProductCategory.objects.create(
            name='云产品', code='PC-CLOUD-PRODUCT'
        )

        response = self.client.post(
            reverse('contract:product_add'),
            {
                'name': '云主机',
                'code': '',
                'category': str(category.id),
                'specs': '8核16G',
                'unit': '台',
                'price': '299.50',
                'remark': '按月销售',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        product = Product.objects.get(name='云主机')
        self.assertRegex(product.code, r'^PR-\d{8}-[0-9A-F]{12}$')
        self.assertEqual(product.category_id, category.id)
        self.assertEqual(product.specs, '8核16G')
        self.assertEqual(product.unit, '台')
        self.assertEqual(str(product.price), '299.50')
        self.assertEqual(product.remark, '按月销售')
        self.assertEqual(product.admin_id, self.user.id)

    def test_product_manual_code_saves_and_reads_back_for_editing(self):
        category = ProductCategory.objects.create(
            name='软件产品', code='PC-SOFTWARE-PRODUCT'
        )
        payload = {
            'name': '协同办公套件',
            'code': 'OFFICE-SUITE-001',
            'category': str(category.id),
            'specs': '企业版',
            'unit': '套',
            'price': '1688.00',
            'remark': '年度订阅',
        }

        response = self.client.post(
            reverse('contract:product_add'),
            payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.json()['code'], 0)
        product = Product.objects.get(code=payload['code'])
        edit_response = self.client.get(
            reverse('contract:product_edit', kwargs={'id': product.id})
        )
        self.assertEqual(edit_response.status_code, 200)
        self.assertContains(edit_response, 'value="OFFICE-SUITE-001"')
        self.assertContains(edit_response, 'value="1688.00"')

        payload.update({'name': '协同办公套件 Pro', 'price': '1888.00'})
        update_response = self.client.post(
            reverse('contract:product_edit', kwargs={'id': product.id}),
            payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(update_response.json()['code'], 0)
        product.refresh_from_db()
        self.assertEqual(product.name, '协同办公套件 Pro')
        self.assertEqual(str(product.price), '1888.00')

        list_response = self.client.get(
            reverse('contract:product_datalist'),
            {'page': 1, 'limit': 20},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        list_item = next(item for item in list_response.json()['data'] if item['id'] == product.id)
        self.assertEqual(list_item['code'], 'OFFICE-SUITE-001')
        self.assertEqual(list_item['category'], '软件产品')
        self.assertEqual(list_item['price'], '1888.00')

    def test_product_form_serializes_the_native_form_on_submit(self):
        response = self.client.get(reverse('contract:product_add'))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn('new FormData(this)', html)
        self.assertIn('processData: false', html)
        self.assertIn('contentType: false', html)
        self.assertNotIn('data: data.field', html)

    def test_product_form_lists_categories_managed_by_product_category_page(self):
        category = ProductCategory.objects.create(
            name='云资源', code='PC-CLOUD-RESOURCE'
        )

        response = self.client.get(reverse('contract:product_add'))
        self.assertContains(response, 'name="category"')
        self.assertContains(response, f'value="{category.id}">云资源</option>')

        category.name = '云资源服务'
        category.is_active = False
        category.save()

        inactive_response = self.client.get(reverse('contract:product_add'))
        self.assertNotContains(
            inactive_response, f'value="{category.id}">云资源服务</option>'
        )

    def test_sales_contract_list_exposes_scan_preview_state(self):
        contract = Contract.objects.create(
            code='HT-20260613-002',
            name='列表扫描件合同',
            customer='测试客户',
            customer_id=100,
            cost='1200.00',
            sign_time=1781308800,
            start_time=1781308800,
            end_time=1783900800,
            admin_id=self.user.id,
        )
        contract.scan_file.save(
            'signed-contract.pdf',
            SimpleUploadedFile(
                'signed-contract.pdf',
                b'%PDF-1.4 signed contract scan',
                content_type='application/pdf'
            )
        )

        response = self.client.get(reverse('contract:contract_sales_datalist'))

        self.assertEqual(response.json()['code'], 0)
        row = response.json()['data'][0]
        self.assertTrue(row['has_scan_file'])
        self.assertIn('/media/contract_scans/', row['scan_file_url'])

    def test_sales_contract_page_renders_layui_toolbar_template(self):
        response = self.client.get(reverse('contract:contract_sales'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['X-Frame-Options'], 'SAMEORIGIN')
        self.assertContains(response, 'contractToolBar')

    @patch('docx.Document', side_effect=Exception('not a standard docx'))
    def test_parse_contract_file_falls_back_to_ooxml_text_extraction(self, mock_document):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as zf:
            zf.writestr(
                'word/document.xml',
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body><w:p><w:r><w:t>兜底提取的合同正文</w:t></w:r></w:p></w:body></w:document>'
            )
        buffer.seek(0)

        uploaded = SimpleUploadedFile(
            'fallback.docx',
            buffer.read(),
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )

        text = parse_contract_file(uploaded)

        self.assertIn('兜底提取的合同正文', text)

    @unittest.skipUnless(fitz is not None, "PyMuPDF 未安装，跳过 PDF OCR 解析测试")
    @patch('apps.contract.contract_review_service._ocr_pdf_page_with_ai', create=True)
    def test_parse_contract_file_uses_ai_ocr_for_scanned_pdf(self, mock_ocr_page):
        pdf = io.BytesIO()
        doc = fitz.open()
        doc.new_page(width=595, height=842)
        doc.save(pdf)
        doc.close()
        pdf.seek(0)

        mock_ocr_page.return_value = '扫描件合同正文 OCR 识别结果'
        uploaded = SimpleUploadedFile(
            'scanned.pdf',
            pdf.read(),
            content_type='application/pdf'
        )

        result = parse_contract_file(uploaded, include_meta=True)

        self.assertEqual(result['text'], '扫描件合同正文 OCR 识别结果')
        self.assertTrue(result['ocr_used'])
        self.assertEqual(result['parse_method'], 'pdf_ocr')
        self.assertIn('OCR', result['accuracy_notice'])

    @patch('docx.Document', side_effect=Exception('not a word file, content type is themeManager+xml'))
    def test_ai_contract_file_parse_api_falls_back_to_ooxml_text_extraction(self, mock_document):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as zf:
            zf.writestr(
                'custom/themeManager.xml',
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<root><p>主题包中的合同正文</p><p>合同金额：85000元</p></root>'
            )
            zf.writestr(
                'word/document.xml',
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body><w:p><w:r><w:t>接口兜底提取成功</w:t></w:r></w:p></w:body></w:document>'
            )
        buffer.seek(0)

        uploaded = SimpleUploadedFile(
            'theme-fallback.docx',
            buffer.read(),
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )

        request = self.factory.post(
            reverse('contract:ai_contract_file_parse'),
            {'file': uploaded, 'contract_id': ''}
        )
        request.user = self.user
        response = ai_contract_file_parse_api(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)
        self.assertIn('接口兜底提取成功', payload['data']['full_text'])
        self.assertGreater(payload['data']['text_length'], 0)

    @unittest.skipUnless(fitz is not None, "PyMuPDF 未安装，跳过 PDF OCR 解析测试")
    @patch('apps.contract.contract_review_service._ocr_pdf_page_with_ai', create=True)
    def test_ai_contract_file_parse_api_returns_ocr_metadata_for_scanned_pdf(self, mock_ocr_page):
        pdf = io.BytesIO()
        doc = fitz.open()
        doc.new_page(width=595, height=842)
        doc.save(pdf)
        doc.close()
        pdf.seek(0)

        mock_ocr_page.return_value = '扫描件合同识别文本'
        uploaded = SimpleUploadedFile(
            'scanned.pdf',
            pdf.read(),
            content_type='application/pdf'
        )

        request = self.factory.post(
            reverse('contract:ai_contract_file_parse'),
            {'file': uploaded, 'contract_id': ''}
        )
        request.user = self.user
        response = ai_contract_file_parse_api(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['data']['full_text'], '扫描件合同识别文本')
        self.assertTrue(payload['data']['ocr_used'])
        self.assertEqual(payload['data']['parse_method'], 'pdf_ocr')
        self.assertIn('人工复核', payload['data']['accuracy_notice'])
        self.assertTrue(payload['data']['focus_review_fields'])
        self.assertEqual(payload['data']['focus_review_fields'][0]['field'], '合同编号')

    @unittest.skipUnless(fitz is not None, "PyMuPDF 未安装，跳过 PDF OCR 解析测试")
    @patch('apps.contract.contract_review_service._ocr_pdf_page_with_ai', create=True)
    def test_ai_contract_file_parse_api_updates_contract_without_status_field_error(self, mock_ocr_page):
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='change_contract',
        ))
        contract = Contract.objects.create(
            code='HT-20260703-UPLOAD-001',
            name='上传联调合同',
            customer='测试客户',
            customer_id=100,
            cost='8500.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )
        pdf = io.BytesIO()
        doc = fitz.open()
        doc.new_page(width=595, height=842)
        doc.save(pdf)
        doc.close()
        pdf.seek(0)

        mock_ocr_page.return_value = '扫描件更新后的合同正文'
        uploaded = SimpleUploadedFile(
            'linked-scanned.pdf',
            pdf.read(),
            content_type='application/pdf'
        )

        request = self.factory.post(
            reverse('contract:ai_contract_file_parse'),
            {'file': uploaded, 'contract_id': str(contract.id)}
        )
        request.user = self.user
        response = ai_contract_file_parse_api(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)

        contract.refresh_from_db()
        self.assertEqual(contract.content, '扫描件更新后的合同正文')
        self.assertTrue(bool(contract.scan_file))

    def test_ai_review_page_prefills_existing_attachment_content(self):
        contract = Contract.objects.create(
            code='HT-20260630-001',
            name='AI审查附件自动带入合同',
            customer='测试客户',
            customer_id=100,
            cost='6800.00',
            subject_id='深圳市平静科技有限公司',
            sign_time=1782777600,
            start_time=1782777600,
            end_time=1785456000,
            admin_id=self.user.id,
            content='',
            remark='备注内容不应优先于附件',
        )
        contract.scan_file.save(
            'auto-review.txt',
            SimpleUploadedFile(
                'auto-review.txt',
                '这是附件中的合同正文'.encode('utf-8'),
                content_type='text/plain'
            )
        )
        contract.content = ''
        contract.save(update_fields=['content'])

        request = self.factory.get(reverse('contract:ai_review_page', args=[contract.id]))
        request.user = self.user
        response = ai_review_page(request, contract.id)

        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn('已自动读取合同附件', html)
        self.assertIn('这是附件中的合同正文', html)
        self.assertIn('甲方 - 深圳市平静科技有限公司', html)

        contract.refresh_from_db()
        self.assertEqual(contract.content, '这是附件中的合同正文')

    @patch('apps.contract.ai_review_views.parse_contract_file')
    def test_ai_review_page_shows_ocr_notice_for_auto_loaded_attachment(self, mock_parse_contract_file):
        contract = Contract.objects.create(
            code='HT-20260703-ATTACH-001',
            name='扫描件附件提示合同',
            customer='测试客户',
            customer_id=100,
            cost='8500.00',
            subject_id='深圳市平静科技有限公司',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
            content='',
        )
        contract.scan_file.save(
            'scanned-auto.pdf',
            SimpleUploadedFile(
                'scanned-auto.pdf',
                b'%PDF-1.4 fake scanned pdf',
                content_type='application/pdf'
            )
        )
        contract.content = ''
        contract.save(update_fields=['content'])

        mock_parse_contract_file.return_value = {
            'text': '扫描件自动带入的合同正文',
            'parse_method': 'pdf_ocr',
            'ocr_used': True,
            'accuracy_notice': '当前文件疑似扫描件，已启用 OCR 识别。请人工复核金额、日期、签署主体等关键信息。',
        }

        request = self.factory.get(reverse('contract:ai_review_page', args=[contract.id]))
        request.user = self.user
        response = ai_review_page(request, contract.id)

        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn('扫描件自动带入的合同正文', html)
        self.assertIn('请人工复核金额、日期、签署主体等关键信息', html)
        self.assertIn('OCR重点复核', html)
        self.assertIn('合同金额', html)

    @patch('apps.contract.ai_review_views.legal_consultation')
    def test_legal_consultation_api_creates_history_record(self, mock_legal_consultation):
        mock_legal_consultation.return_value = {
            'success': True,
            'question': '解除劳动合同怎么写？',
            'answer': '【整体结论】建议补充解除原因和补偿标准。'
        }
        contract = Contract.objects.create(
            code='HT-20260630-002',
            name='法律咨询历史合同',
            customer='测试客户',
            customer_id=100,
            cost='5000.00',
            sign_time=1782777600,
            start_time=1782777600,
            end_time=1785456000,
            admin_id=self.user.id,
        )

        request = self.factory.post(
            reverse('contract:ai_legal_consultation'),
            data='{"question":"解除劳动合同怎么写？","context":"员工主动离职","contract_id":%s}' % contract.id,
            content_type='application/json'
        )
        request.user = self.user
        response = ai_legal_consultation_api(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)

        record = ContractLegalConsultRecord.objects.get()
        self.assertEqual(record.user_id, self.user.id)
        self.assertEqual(record.contract_id, contract.id)
        self.assertEqual(record.query_type, 'consultation')
        self.assertEqual(record.question, '解除劳动合同怎么写？')
        self.assertEqual(record.context, '员工主动离职')
        self.assertIn('补充解除原因', record.answer)

    def test_legal_consultation_history_api_returns_latest_records(self):
        older = ContractLegalConsultRecord.objects.create(
            user=self.user,
            query_type='consultation',
            question='旧问题',
            answer='旧回答',
            success=True,
        )
        newer = ContractLegalConsultRecord.objects.create(
            user=self.user,
            query_type='knowledge',
            question='最新知识查询',
            answer='最新回答',
            success=True,
        )

        request = self.factory.get(reverse('contract:ai_legal_consultation_history'))
        request.user = self.user
        response = ai_legal_consultation_history_api(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        data = payload['data']
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]['id'], newer.id)
        self.assertEqual(data[0]['query_type'], 'knowledge')
        self.assertEqual(data[1]['id'], older.id)

    @patch('apps.contract.ai_review_views.contract_review_service.quick_review')
    def test_quick_review_api_returns_normalized_payload(self, mock_quick_review):
        mock_quick_review.return_value = {
            'risk_level': 'medium',
            'key_risks': ['付款节点未明确', '违约责任不对等'],
            'brief_summary': '合同存在中等风险，建议补充付款和违约条款细节。'
        }

        request = self.factory.post(
            reverse('contract:ai_contract_quick_review'),
            data='{"contract_text":"甲方应于验收后付款，乙方承担违约责任。"}',
            content_type='application/json'
        )
        request.user = self.user
        response = ai_contract_quick_review_api(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['data']['risk_level'], 'medium')
        self.assertIn('付款节点未明确', payload['data']['key_risks'])
        self.assertIn('中等风险', payload['data']['brief_summary'])

    @patch('apps.contract.ai_review_views.contract_review_service.quick_review')
    def test_quick_review_api_creates_history_record_when_contract_id_provided(self, mock_quick_review):
        mock_quick_review.return_value = {
            'risk_level': 'high',
            'key_risks': ['补偿金额可能低于法定标准', '违约责任不对等'],
            'brief_summary': '建议先补足关键条款，再进入完整审查。'
        }
        contract = Contract.objects.create(
            code='HT-20260703-001',
            name='快速审查留痕合同',
            customer='测试客户',
            customer_id=100,
            cost='8800.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )

        request = self.factory.post(
            reverse('contract:ai_contract_quick_review'),
            data=json.dumps({
                'contract_id': contract.id,
                'contract_text': '甲方支付8500元解除劳动关系，乙方违约需双倍返还。',
                'our_role': '甲方 - 深圳市平静科技有限公司',
                'core_demands': '控制解除协议中的补偿和违约风险',
            }),
            content_type='application/json'
        )
        request.user = self.user
        response = ai_contract_quick_review_api(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)

        review = ContractAIReview.objects.get(contract=contract)
        self.assertEqual(review.review_type, 'quick')
        self.assertEqual(review.overall_risk_level, 'high')
        self.assertEqual(review.overall_summary, '建议先补足关键条款，再进入完整审查。')
        self.assertEqual(review.contract_info['our_role'], '甲方 - 深圳市平静科技有限公司')
        self.assertEqual(review.contract_info['core_demands'], '控制解除协议中的补偿和违约风险')
        self.assertIn('补偿金额可能低于法定标准', review.raw_response)
        raw_response = json.loads(review.raw_response)
        self.assertIn('focus_review_fields', raw_response)
        self.assertEqual(raw_response['focus_review_fields'][0]['field'], '合同编号')

    @patch('apps.contract.ai_review_views.contract_review_service.quick_review')
    def test_review_preview_api_returns_preliminary_result_without_creating_history(self, mock_quick_review):
        mock_quick_review.return_value = {
            'risk_level': 'medium',
            'key_risks': ['付款节点未明确', '签订时间待核对'],
            'brief_summary': '建议先关注付款与签署时间字段。'
        }
        contract = Contract.objects.create(
            code='HT-20260703-PREVIEW-001',
            name='预评估合同',
            customer='测试客户A',
            customer_id=101,
            cost='9800.00',
            subject_id='深圳市平静科技有限公司',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )

        request = self.factory.post(
            reverse('contract:ai_contract_review_preview', args=[contract.id]),
            data=json.dumps({
                'contract_text': (
                    '合同编号：HT-20260703-PREVIEW-001\n'
                    '合同名称：预评估合同\n'
                    '甲方：深圳市平静科技有限公司\n'
                    '乙方：测试客户A\n'
                    '合同金额：9800元\n'
                    '甲方应于验收后付款。'
                ),
                'our_role': '甲方 - 深圳市平静科技有限公司',
                'core_demands': '先快速看风险，再补全逐条审查'
            }),
            content_type='application/json'
        )
        request.user = self.user
        response = ai_contract_review_preview_api(request, contract.id)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)
        self.assertTrue(payload['data']['pending_full_review'])
        self.assertEqual(payload['data']['quick_review_result']['risk_level'], 'medium')
        self.assertEqual(payload['data']['overall_assessment']['risk_level'], 'medium')
        self.assertTrue(payload['data']['focus_review_fields'])
        self.assertTrue(payload['data']['data_cross_check'])
        self.assertEqual(ContractAIReview.objects.count(), 0)

    @patch('apps.contract.ai_review_views.contract_review_service.quick_review')
    def test_review_preview_api_includes_case_style_display_report(self, mock_quick_review):
        mock_quick_review.return_value = {
            'risk_level': 'medium',
            'key_risks': ['付款节点未明确', '签订时间待核对'],
            'brief_summary': '建议先关注付款与签署时间字段。'
        }
        contract = Contract.objects.create(
            code='HT-20260706-PREVIEW-CASE-001',
            name='解除劳动关系协议书（特殊离职）',
            customer='测试客户J',
            customer_id=110,
            cost='9800.00',
            subject_id='深圳市平静科技有限公司',
            sign_time=1783296000,
            start_time=1783296000,
            end_time=1785888000,
            admin_id=self.user.id,
        )

        request = self.factory.post(
            reverse('contract:ai_contract_review_preview', args=[contract.id]),
            data=json.dumps({
                'contract_text': '第一条 双方协商一致解除劳动合同。',
                'our_role': '甲方（深圳市平静科技有限公司）',
                'core_demands': '确保解除劳动关系的合法合规性，避免后续劳动纠纷和法律风险'
            }),
            content_type='application/json'
        )
        request.user = self.user
        response = ai_contract_review_preview_api(request, contract.id)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        display_report = payload['data']['display_report']
        self.assertEqual(display_report['section_titles']['overall_assessment'], '📊 总体评估')
        self.assertEqual(display_report['contract_info'][0]['label'], '合同名称/类型')
        self.assertEqual(display_report['contract_info'][0]['value'], '解除劳动关系协议书（特殊离职）')
        self.assertEqual(display_report['overall_assessment']['risk_display'], '🟡中风险')
        self.assertIn('详细修改建议正在准备中', display_report['overall_assessment']['final_recommendation'])

    @patch('apps.contract.ai_review_views._start_contract_full_review_job')
    def test_full_review_api_starts_background_job_and_returns_pending_status(self, mock_start_job):
        contract = Contract.objects.create(
            code='HT-20260703-ASYNC-001',
            name='异步审查合同',
            customer='测试客户B',
            customer_id=102,
            cost='15800.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )

        request = self.factory.post(
            reverse('contract:ai_contract_review', args=[contract.id]),
            data=json.dumps({
                'contract_text': '第一条 付款条款\n甲方于验收后付款。\n第二条 违约责任\n乙方违约承担责任。',
                'our_role': '甲方',
                'core_demands': '先返回任务状态'
            }),
            content_type='application/json'
        )
        request.user = self.user
        response = ai_contract_review_api(request, contract.id)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)
        self.assertTrue(payload['data']['pending'])
        self.assertIn(payload['data']['status'], ['queued', 'running'])

        review = ContractAIReview.objects.get(contract=contract)
        self.assertEqual(review.review_type, 'full')
        self.assertEqual(review.overall_summary, 'AI正在生成逐条审查意见，请稍候刷新查看。')
        self.assertTrue(mock_start_job.called)

    def test_review_status_api_returns_current_review_progress(self):
        contract = Contract.objects.create(
            code='HT-20260703-STATUS-001',
            name='状态查询合同',
            customer='测试客户C',
            customer_id=103,
            cost='16800.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )
        review = ContractAIReview.objects.create(
            contract=contract,
            review_version=1,
            review_type='full',
            contract_info={'contract_name': contract.name},
            overall_risk_level='unknown',
            overall_summary='AI正在生成逐条审查意见，请稍候刷新查看。',
            raw_response=json.dumps({'task_status': 'running'}, ensure_ascii=False),
            is_latest=True,
        )

        request = self.factory.get(reverse('contract:ai_contract_review_status', args=[review.id]))
        request.user = self.user
        response = ai_contract_review_status_api(request, review.id)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['data']['review_id'], review.id)
        self.assertEqual(payload['data']['status'], 'running')
        self.assertTrue(payload['data']['pending'])

    def test_review_history_api_returns_full_and_quick_records(self):
        contract = Contract.objects.create(
            code='HT-20260703-002',
            name='审查历史合同',
            customer='测试客户',
            customer_id=100,
            cost='12000.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )
        full_review = ContractAIReview.objects.create(
            contract=contract,
            review_version=1,
            review_type='full',
            contract_info={'contract_name': contract.name},
            overall_risk_level='medium',
            overall_summary='完整审查提示付款条件需补充。',
            is_latest=False,
        )
        quick_review = ContractAIReview.objects.create(
            contract=contract,
            review_version=2,
            review_type='quick',
            contract_info={'contract_name': contract.name},
            overall_risk_level='high',
            overall_summary='快速评估发现补偿金额和违约责任风险。',
            is_latest=True,
        )

        request = self.factory.get(reverse('contract:ai_contract_review_history', args=[contract.id]))
        request.user = self.user
        response = ai_contract_review_history_api(request, contract.id)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        data = payload['data']
        self.assertEqual([item['id'] for item in data], [quick_review.id, full_review.id])
        self.assertEqual(data[0]['review_type'], 'quick')
        self.assertEqual(data[0]['review_type_label'], '快速评估')
        self.assertTrue(data[0]['is_latest'])
        self.assertEqual(data[0]['task_status'], 'completed')
        self.assertEqual(data[1]['review_type'], 'full')
        self.assertEqual(data[1]['review_type_label'], '完整审查')
        self.assertEqual(data[1]['task_status'], 'completed')

    def test_review_history_api_includes_pending_and_failed_task_status(self):
        contract = Contract.objects.create(
            code='HT-20260703-004',
            name='任务状态历史合同',
            customer='测试客户D',
            customer_id=104,
            cost='18800.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )
        failed_review = ContractAIReview.objects.create(
            contract=contract,
            review_version=1,
            review_type='full',
            contract_info={'contract_name': contract.name},
            overall_risk_level='unknown',
            overall_summary='详细审查生成失败，请重试。',
            raw_response=json.dumps({'task_status': 'failed', 'task_error': 'LLM timeout'}, ensure_ascii=False),
            is_latest=True,
        )
        running_review = ContractAIReview.objects.create(
            contract=contract,
            review_version=2,
            review_type='full',
            contract_info={'contract_name': contract.name},
            overall_risk_level='unknown',
            overall_summary='AI正在生成逐条审查意见，请稍候刷新查看。',
            raw_response=json.dumps({'task_status': 'running'}, ensure_ascii=False),
            is_latest=False,
        )

        request = self.factory.get(reverse('contract:ai_contract_review_history', args=[contract.id]))
        request.user = self.user
        response = ai_contract_review_history_api(request, contract.id)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))
        data = payload['data']
        self.assertEqual(data[0]['id'], running_review.id)
        self.assertEqual(data[0]['task_status'], 'running')
        self.assertEqual(data[1]['id'], failed_review.id)
        self.assertEqual(data[1]['task_status'], 'failed')
        self.assertEqual(data[1]['task_error'], 'LLM timeout')

    def test_review_history_page_renders_for_right_popup(self):
        contract = Contract.objects.create(
            code='HT-20260703-POPUP-001',
            name='右侧记录页合同',
            customer='测试客户F',
            customer_id=106,
            cost='22800.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )

        request = self.factory.get(reverse('contract:ai_review_history_page', args=[contract.id]))
        request.user = self.user
        response = ai_review_history_page(request, contract.id)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '合同审查记录')
        self.assertContains(response, contract.name)

    def test_review_detail_api_returns_quick_and_full_payloads(self):
        contract = Contract.objects.create(
            code='HT-20260703-003',
            name='审查详情合同',
            customer='测试客户',
            customer_id=100,
            cost='13600.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )
        quick_review = ContractAIReview.objects.create(
            contract=contract,
            review_version=1,
            review_type='quick',
            contract_info={'contract_name': contract.name, 'our_role': '甲方'},
            overall_risk_level='medium',
            overall_summary='快速评估提示付款节点未明确。',
            raw_response=json.dumps({
                'risk_level': 'medium',
                'brief_summary': '快速评估提示付款节点未明确。',
                'key_risks': ['付款节点未明确', '争议解决条款缺失'],
                'focus_review_fields': [
                    {'field': '合同金额', 'extracted_value': '8500元', 'system_value': '13600.00元', 'match': False, 'status': '⚠️ 不一致', 'detail': '金额不一致'}
                ]
            }, ensure_ascii=False),
            is_latest=False,
        )
        full_review = ContractAIReview.objects.create(
            contract=contract,
            review_version=2,
            review_type='full',
            contract_info={'contract_name': contract.name, 'our_role': '甲方'},
            overall_risk_level='high',
            overall_summary='完整审查提示违约责任不对等。',
            clause_reviews=[{'clause_no': '第二条', 'title': '违约责任', 'risk_level': 'high'}],
            review_conclusion=[{'clause_no': '第二条', 'action': '必须修改'}],
            final_recommendation='建议修改后签署',
            data_cross_check=[{'field': '合同金额', 'status': '⚠️ 不一致', 'match': False}],
            raw_response=json.dumps({
                'focus_review_fields': [
                    {'field': '合同金额', 'extracted_value': '8500元', 'system_value': '13600.00元', 'match': False, 'status': '⚠️ 不一致', 'detail': '金额不一致'},
                    {'field': '签订时间', 'extracted_value': '', 'system_value': '2026-07-03', 'match': False, 'status': '⊘ 原文未提及', 'detail': '合同原文中未识别到该字段，请人工核对。'}
                ]
            }, ensure_ascii=False),
            is_latest=True,
        )

        quick_request = self.factory.get(reverse('contract:ai_contract_review_detail', args=[quick_review.id]))
        quick_request.user = self.user
        quick_response = ai_contract_review_detail_api(quick_request, quick_review.id)

        full_request = self.factory.get(reverse('contract:ai_contract_review_detail', args=[full_review.id]))
        full_request.user = self.user
        full_response = ai_contract_review_detail_api(full_request, full_review.id)

        quick_payload = json.loads(quick_response.content.decode('utf-8'))['data']
        full_payload = json.loads(full_response.content.decode('utf-8'))['data']

        self.assertEqual(quick_payload['review_type'], 'quick')
        self.assertEqual(quick_payload['review_type_label'], '快速评估')
        self.assertEqual(quick_payload['quick_review_result']['key_risks'][0], '付款节点未明确')
        self.assertEqual(quick_payload['focus_review_fields'][0]['field'], '合同金额')
        self.assertEqual(quick_payload['focus_review_summary']['attention_count'], 1)
        self.assertEqual(full_payload['review_type'], 'full')
        self.assertEqual(full_payload['overall_assessment']['final_recommendation'], '建议修改后签署')
        self.assertEqual(full_payload['data_cross_check'][0]['field'], '合同金额')
        self.assertEqual(full_payload['focus_review_fields'][1]['field'], '签订时间')
        self.assertEqual(full_payload['focus_review_summary']['missing_count'], 1)
        self.assertEqual(full_payload['status'], 'completed')
        self.assertFalse(full_payload['failed'])

    def test_review_detail_api_includes_failed_task_state(self):
        contract = Contract.objects.create(
            code='HT-20260703-005',
            name='失败详情合同',
            customer='测试客户E',
            customer_id=105,
            cost='19800.00',
            sign_time=1783036800,
            start_time=1783036800,
            end_time=1785715200,
            admin_id=self.user.id,
        )
        review = ContractAIReview.objects.create(
            contract=contract,
            review_version=1,
            review_type='full',
            contract_info={'contract_name': contract.name, 'our_role': '甲方'},
            overall_risk_level='unknown',
            overall_summary='详细审查生成失败，请重试。',
            raw_response=json.dumps({'task_status': 'failed', 'task_error': 'upstream unavailable'}, ensure_ascii=False),
            is_latest=True,
        )

        request = self.factory.get(reverse('contract:ai_contract_review_detail', args=[review.id]))
        request.user = self.user
        response = ai_contract_review_detail_api(request, review.id)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))['data']
        self.assertEqual(payload['status'], 'failed')
        self.assertTrue(payload['failed'])
        self.assertFalse(payload['pending'])
        self.assertEqual(payload['task_error'], 'upstream unavailable')

    def test_review_detail_api_includes_case_style_display_report(self):
        contract = Contract.objects.create(
            code='HT-20260706-CASE-001',
            name='解除劳动关系协议书（特殊离职）',
            customer='测试客户I',
            customer_id=109,
            cost='8500.00',
            subject_id='深圳市平静科技有限公司',
            sign_time=1783296000,
            start_time=1783296000,
            end_time=1785888000,
            admin_id=self.user.id,
        )
        review = ContractAIReview.objects.create(
            contract=contract,
            review_version=1,
            review_type='full',
            contract_info={
                'contract_name': '解除劳动关系协议书（特殊离职）',
                'contract_type': '',
                'our_role': '甲方（深圳市平静科技有限公司）',
                'core_demands': '确保解除劳动关系的合法合规性，避免后续劳动纠纷和法律风险',
            },
            overall_risk_level='high',
            overall_summary='本协议整体框架基本完整，但在补偿金额合理性、支付条件明确性、违约责任对等方面存在中高风险，建议重点修改第2条、第8条，并完善第3条的支付细节。',
            clause_reviews=[
                {
                    'clause_no': '第二条',
                    'title': '补偿金额条款',
                    'original_summary': '甲方支付乙方8500元，包括全部应付款项',
                    'risk_analysis': '补偿金额是否合理需要根据乙方工作年限、月工资标准等计算。',
                    'risk_level': 'high',
                    'suggestion': '建议明确补偿构成明细，并确保总额不低于法定标准。',
                }
            ],
            review_conclusion=[
                {'clause_no': '第二条', 'title': '补偿金额条款', 'risk_level': 'high', 'action': '必须修改'}
            ],
            final_recommendation='建议修改后签署。重点确保补偿金额的合法性和违约责任的对等性。',
            raw_response=json.dumps({}, ensure_ascii=False),
            is_latest=True,
        )

        request = self.factory.get(reverse('contract:ai_contract_review_detail', args=[review.id]))
        request.user = self.user
        response = ai_contract_review_detail_api(request, review.id)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode('utf-8'))['data']
        display_report = payload['display_report']
        self.assertEqual(display_report['section_titles']['contract_info'], '📄 合同信息')
        self.assertEqual(display_report['contract_info'][0]['label'], '合同名称/类型')
        self.assertEqual(display_report['contract_info'][0]['value'], '解除劳动关系协议书（特殊离职）')
        self.assertEqual(display_report['clause_reviews'][0]['heading'], '第二条 [补偿金额条款]')
        self.assertEqual(display_report['clause_reviews'][0]['risk_display'], '🔴高风险')
        self.assertEqual(display_report['review_conclusion']['rows'][0]['risk_display'], '🔴 高风险')
        self.assertIn('建议修改后签署', display_report['review_conclusion']['final_recommendation'])

    def test_contract_review_service_quick_review_accepts_direct_dict_payload(self):
        service = ContractReviewService()
        with patch.object(service.tool, '_call_ai', return_value={
            'risk_level': 'low',
            'key_risks': ['争议解决条款建议补充管辖地'],
            'brief_summary': '整体风险较低，但建议补充争议解决细节。'
        }):
            result = service.quick_review('本合同约定双方合作事项。')

        self.assertEqual(result['risk_level'], 'low')
        self.assertIn('争议解决条款', result['key_risks'][0])
        self.assertIn('整体风险较低', result['brief_summary'])

    def test_contract_review_service_review_contract_builds_fallback_when_ai_output_invalid(self):
        service = ContractReviewService()
        with patch.object(service.tool, '_call_ai', side_effect=[
            {'analysis': '分析处理过程中遇到问题，请稍后重试'},
            {'analysis': '仍然没有返回合法json'}
        ]):
            result = service.review_contract(
                contract_text='第一条 付款条款\n甲方应在收到发票后7日内付款。\n第二条 违约责任\n乙方违约应双倍赔偿。',
                contract_name='测试合同',
                our_role='甲方',
                core_demands='控制付款和违约风险',
            )

        self.assertEqual(result['contract_info']['contract_name'], '测试合同')
        self.assertTrue(result.get('fallback_used'))
        self.assertIn(result['overall_assessment']['risk_level'], ['medium', 'high'])
        self.assertGreater(len(result['clause_reviews']), 0)

    def test_contract_review_service_uses_parseable_quick_review_dict(self):
        service = ContractReviewService()
        with patch.object(service.tool, '_call_ai', return_value={
            'analysis': {
                'risk_level': 'high',
                'key_risks': ['金额不清晰', '违约责任不对等'],
                'brief_summary': '整体风险较高。'
            }
        }):
            result = service.quick_review('甲方应付款，乙方违约赔偿。')

        self.assertEqual(result['risk_level'], 'high')
        self.assertEqual(result['key_risks'][0], '金额不清晰')
        self.assertIn('整体风险较高', result['brief_summary'])

    def test_contract_review_service_splits_long_contract_and_merges_results(self):
        service = ContractReviewService()
        long_text = (
            "第一条 付款条款\n" + ("甲方应在验收后付款。" * 500) +
            "\n第二条 违约责任\n" + ("乙方违约应承担赔偿责任。" * 500)
        )
        def fake_ai_call(*args, **kwargs):
            prompt = kwargs.get('prompt', '') or ''
            if '第二条 违约责任' in prompt:
                return {
                    'contract_info': {'contract_name': '长合同'},
                    'overall_assessment': {'risk_level': 'high', 'summary': '第二段违约责任较重', 'final_recommendation': '建议修改后签署'},
                    'clause_reviews': [
                        {
                            'clause_no': '第二条',
                            'title': '违约责任',
                            'original_summary': '乙方违约应承担赔偿责任',
                            'risk_analysis': '违约责任不对等',
                            'risk_level': 'high',
                            'suggestion': '调整为对等责任'
                        }
                    ],
                    'review_conclusion': []
                }
            return {
                'contract_info': {'contract_name': '长合同'},
                'overall_assessment': {'risk_level': 'medium', 'summary': '第一段需关注付款条件', 'final_recommendation': '建议修改后签署'},
                'clause_reviews': [
                    {
                        'clause_no': '第一条',
                        'title': '付款条款',
                        'original_summary': '甲方应在验收后付款',
                        'risk_analysis': '付款触发条件不清晰',
                        'risk_level': 'medium',
                        'suggestion': '明确付款节点'
                    }
                ],
                'review_conclusion': []
            }

        with patch.object(service.tool, '_call_ai', side_effect=fake_ai_call) as mock_call:
            result = service.review_contract(
                contract_text=long_text,
                contract_name='长合同',
                our_role='甲方',
                core_demands='控制付款和违约风险',
            )

        self.assertGreaterEqual(mock_call.call_count, 2)
        self.assertEqual(result['overall_assessment']['risk_level'], 'high')
        self.assertEqual(len(result['clause_reviews']), 2)
        self.assertEqual(result['clause_reviews'][0]['clause_no'], '第一条')
        self.assertEqual(result['clause_reviews'][1]['clause_no'], '第二条')

    def test_contract_review_prompt_requires_cautious_risk_grading_and_case_style(self):
        service = ContractReviewService()

        prompt = service._build_review_prompt(
            contract_text='第一条 双方协商一致解除劳动合同。',
            contract_name='解除劳动关系协议书（特殊离职）',
            our_role='甲方（深圳市平静科技有限公司）',
            core_demands='确保解除劳动关系的合法合规性，避免后续劳动纠纷和法律风险',
        )

        self.assertIn('风险定级必须谨慎', prompt)
        self.assertIn('高风险仅适用于', prompt)
        self.assertIn('📄 合同信息', prompt)
        self.assertIn('📊 总体评估', prompt)
        self.assertIn('🔍 逐条审查意见', prompt)
        self.assertIn('📋 审查结论汇总', prompt)

    def test_contract_review_service_splits_single_oversized_clause_into_multiple_chunks(self):
        service = ContractReviewService()
        long_text = "第一条 服务内容\n" + ("甲方委托乙方提供持续交付服务，双方按月进行验收与结算。" * 900)

        chunks = service._split_contract_for_review(long_text)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(chunk['text'].strip() for chunk in chunks))
        self.assertTrue(all(len(chunk['text']) <= 7000 for chunk in chunks))

    def test_contract_review_service_skips_second_retry_when_ai_response_obviously_failed(self):
        service = ContractReviewService()
        with patch.object(service.tool, '_call_ai', return_value={'analysis': '分析处理过程中遇到问题，请稍后重试'}) as mock_call:
            result = service.review_contract(
                contract_text='第一条 付款条款\n甲方应在收到发票后7日内付款。',
                contract_name='测试合同',
                our_role='甲方',
                core_demands='控制付款风险',
            )

        self.assertEqual(mock_call.call_count, 1)
        self.assertTrue(result.get('fallback_used'))

    def test_contract_review_service_cross_reference_check_uses_local_extraction(self):
        service = ContractReviewService()
        text = (
            "合同名称：全员培训服务合同\n"
            "合同编号：HT-2026-1008\n"
            "甲方：深圳市平静科技有限公司\n"
            "乙方：客户公司H\n"
            "合同金额：80000元\n"
            "签订时间：2026年07月01日\n"
            "合同开始时间：2026年07月05日\n"
            "合同结束时间：2026年12月31日\n"
        )
        system_data = {
            "合同编号": "HT-2026-1008",
            "合同名称": "全员培训服务合同",
            "合同金额": "80000元",
            "客户名称": "客户公司H",
            "签约主体": "深圳市平静科技有限公司",
            "合同开始时间": "2026-07-05",
            "合同结束时间": "2026-12-31",
            "签订时间": "2026-07-01",
        }

        result = service.cross_reference_check(text, system_data)
        status_map = {item['field']: item for item in result}

        self.assertEqual(status_map['合同编号']['status'], '✅ 一致')
        self.assertEqual(status_map['合同金额']['status'], '✅ 一致')
        self.assertEqual(status_map['客户名称']['status'], '✅ 一致')
        self.assertEqual(status_map['签约主体']['status'], '✅ 一致')
        self.assertEqual(status_map['合同开始时间']['status'], '✅ 一致')
