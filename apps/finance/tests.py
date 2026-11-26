import json
import shutil
import tempfile
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.test import TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from apps.contract.models import Contract, Purchase, Supplier
from apps.customer.models import Customer, CustomerContract, CustomerOrder
from apps.inventory.models import DeliveryNote, PurchaseOrder, SalesOrder, Warehouse
from apps.project.models import Project
from apps.finance.forms import (
    AccountsPayableForm,
    AccountsReceivableForm,
    InvoiceForm,
    PaymentForm,
)
from apps.finance.models import (
    BankReconciliation,
    BankTransaction,
    AccountsPayable,
    AccountsReceivable,
    Expense,
    FinanceAccount,
    FinanceStatus,
    Income,
    Invoice,
    InvoiceRequest,
    OrderFinanceRecord,
    Payment,
)
from apps.finance.services import (
    FinanceLinkageService,
    IncomeService,
    PaymentService,
    process_finance_due_reminders,
)
from apps.finance.views import build_receivable_aging_context
from apps.message.models import Message, MessageUserRelation
from apps.disk.models import DiskFile
from apps.user.models import Admin, SystemConfiguration


TEST_MIDDLEWARE = [
    middleware
    for middleware in settings.MIDDLEWARE
    if middleware
    not in {
        "apps.system.middleware.permission_middleware.PermissionMiddleware",
        "apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware",
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinancePaymentFormTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-form-user",
            email="finance-form@example.com",
            password="password123",
            name="财务表单测试员",
            is_superuser=True,
        )
        self.customer = Customer.objects.create(
            name="测试客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )

    def test_payment_form_requires_at_least_one_business_relation(self):
        form = PaymentForm(
            data={
                "amount": "120.50",
                "payment_date": "2026-07-07T10:30",
                "remark": "无关联付款",
            }
        )

        self.assertFalse(form.is_valid())
        self.assertIn("至少关联一项", "".join(form.non_field_errors()))

    def test_payment_form_allows_customer_only_relation(self):
        form = PaymentForm(
            data={
                "customer_id": str(self.customer.id),
                "amount": "200.00",
                "payment_date": "2026-07-07T11:00",
                "remark": "客户独立付款",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinanceCounterpartySelectionFormTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-relation-user",
            email="finance-relation@example.com",
            password="password123",
            name="财务关联测试员",
            is_superuser=True,
        )
        self.client.force_login(
            self.user, backend="apps.user.auth_backend.AdminAuthBackend"
        )
        self.customer = Customer.objects.create(
            name="可搜索客户",
            delete_time=0,
        )
        self.supplier = Supplier.objects.create(
            name="可搜索供应商",
            code="SUP-FINANCE-SEARCH",
            contact_person="财务联系人",
            contact_phone="13800000000",
            is_active=True,
        )

        self.sales_order = CustomerOrder.objects.create(
            customer=self.customer,
            order_number="ORD-AR-SEARCH-001",
            product_name="销售服务",
            amount="880.00",
            order_date=date(2026, 8, 1),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
            order_type="sales",
        )
        self.purchase_order = CustomerOrder.objects.create(
            customer=self.customer,
            supplier=self.supplier,
            order_number="ORD-AP-SEARCH-001",
            product_name="采购物料",
            amount="660.00",
            order_date=date(2026, 8, 2),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
            order_type="purchase",
        )
        # Orders normally receive an account from the save signal. Remove those
        # generated rows here so the form tests cover the unlinked-record path.
        AccountsReceivable.objects.filter(order_id=self.sales_order.id).delete()
        AccountsPayable.objects.filter(order_id=self.purchase_order.id).delete()
        self.expense = Expense.objects.create(
            code="EXP-AP-SEARCH-001",
            subject_id=1,
            admin_id=self.user.id,
            cost="120.00",
            expense_time=1788220800,
            create_time=1788220800,
        )

    def test_receivable_uses_searchable_customer_selection(self):
        form = AccountsReceivableForm(data={
            "code": "AR-SEARCH-001",
            "customer_id": str(self.customer.id),
            "order_id": "0",
            "invoice_id": "0",
            "amount": "100.00",
            "received_amount": "0.00",
            "due_date": "2026-08-10",
            "status": "pending",
            "remark": "客户选择测试",
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["customer_id"], self.customer.id)
        self.assertEqual(form.fields["customer_id"].widget.attrs.get("lay-search"), "")
        self.assertIn("可搜索客户", str(form["customer_id"]))
        self.assertEqual(form.save(commit=False).customer_id, self.customer.id)

    def test_payable_uses_searchable_supplier_selection(self):
        form = AccountsPayableForm(data={
            "code": "AP-SEARCH-001",
            "supplier_id": str(self.supplier.id),
            "expense_id": "0",
            "amount": "100.00",
            "paid_amount": "0.00",
            "due_date": "2026-08-10",
            "status": "pending",
            "remark": "供应商选择测试",
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["supplier_id"], self.supplier.id)
        self.assertEqual(form.fields["supplier_id"].widget.attrs.get("lay-search"), "")
        self.assertIn("可搜索供应商", str(form["supplier_id"]))
        self.assertEqual(form.save(commit=False).supplier_id, self.supplier.id)

    def test_receivable_order_selection_fills_sales_order_data(self):
        form = AccountsReceivableForm(data={
            "code": "AR-ORDER-001",
            "customer_id": "",
            "order_id": str(self.sales_order.id),
            "invoice_id": "",
            "amount": "",
            "received_amount": "0.00",
            "due_date": "",
            "status": "pending",
            "remark": "销售订单自动关联",
        })

        self.assertTrue(form.is_valid(), form.errors)
        account = form.save(commit=False)
        self.assertEqual(account.customer_id, self.customer.id)
        self.assertEqual(account.order_id, self.sales_order.id)
        self.assertEqual(account.amount, Decimal("880.00"))
        self.assertEqual(account.due_date, date(2026, 8, 31))
        self.assertIn("ORD-AR-SEARCH-001", str(form["order_id"]))

    def test_receivable_rejects_purchase_order(self):
        form = AccountsReceivableForm(data={
            "code": "AR-ORDER-002",
            "customer_id": str(self.customer.id),
            "order_id": str(self.purchase_order.id),
            "invoice_id": "",
            "amount": "660.00",
            "received_amount": "0.00",
            "due_date": "2026-09-01",
            "status": "pending",
            "remark": "错误订单类型",
        })

        self.assertFalse(form.is_valid())
        self.assertIn("销售订单", "".join(form.non_field_errors()))

    def test_payable_order_selection_fills_purchase_order_data(self):
        form = AccountsPayableForm(data={
            "code": "AP-ORDER-001",
            "supplier_id": "",
            "order_id": str(self.purchase_order.id),
            "expense_id": "",
            "amount": "",
            "paid_amount": "0.00",
            "due_date": "",
            "status": "pending",
            "remark": "采购订单自动关联",
        })

        self.assertTrue(form.is_valid(), form.errors)
        account = form.save(commit=False)
        self.assertEqual(account.supplier_id, self.supplier.id)
        self.assertEqual(account.order_id, self.purchase_order.id)
        self.assertEqual(account.amount, Decimal("660.00"))
        self.assertEqual(account.due_date, date(2026, 9, 1))
        self.assertIn("ORD-AP-SEARCH-001", str(form["order_id"]))

    def test_payable_expense_selection_fills_expense_amount(self):
        form = AccountsPayableForm(data={
            "code": "AP-EXPENSE-001",
            "supplier_id": "",
            "order_id": "",
            "expense_id": str(self.expense.id),
            "amount": "",
            "paid_amount": "0.00",
            "due_date": "",
            "status": "pending",
            "remark": "报销自动关联",
        })

        self.assertTrue(form.is_valid(), form.errors)
        account = form.save(commit=False)
        self.assertEqual(account.expense_id, self.expense.id)
        self.assertEqual(account.amount, Decimal("120.00"))
        self.assertEqual(account.due_date, date(2026, 9, 1))
        self.assertIn("EXP-AP-SEARCH-001", str(form["expense_id"]))

    def test_duplicate_business_relation_is_rejected(self):
        AccountsReceivable.objects.create(
            code="AR-EXISTS-001",
            customer_id=self.customer.id,
            order_id=self.sales_order.id,
            amount="880.00",
            create_time=1788307200,
        )
        form = AccountsReceivableForm(data={
            "code": "AR-EXISTS-002",
            "customer_id": str(self.customer.id),
            "order_id": str(self.sales_order.id),
            "amount": "880.00",
            "received_amount": "0.00",
            "due_date": "2026-08-31",
            "status": "pending",
        })

        self.assertFalse(form.is_valid())
        self.assertIn("已经存在", "".join(form.non_field_errors()))

    def test_receivable_list_returns_readable_business_relations(self):
        account = AccountsReceivable.objects.create(
            code="AR-LIST-001",
            customer_id=self.customer.id,
            order_id=self.sales_order.id,
            amount="880.00",
            create_time=1788307200,
        )
        request = self.client.get("/finance/advanced/receivable/datalist/")

        self.assertEqual(request.status_code, 200)
        row = next(item for item in request.json()["data"] if item["id"] == account.id)
        self.assertEqual(row["customer_name"], "可搜索客户")
        self.assertEqual(row["order_number"], "ORD-AR-SEARCH-001")

    def test_invoice_and_order_linkage_reuses_one_receivable(self):
        invoice = Invoice.objects.create(
            code="INV-AR-SEARCH-001",
            customer_id=self.customer.id,
            amount="880.00",
            create_time=1788307200,
        )
        FinanceLinkageService.ensure_receivable_for_invoice(invoice)
        order = CustomerOrder.objects.create(
            customer=self.customer,
            order_number="ORD-AR-SEARCH-002",
            product_name="发票关联销售服务",
            amount="880.00",
            order_date=date(2026, 8, 3),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
            order_type="sales",
        )

        FinanceLinkageService.ensure_receivable_for_invoice(invoice, order.id)

        self.assertEqual(
            AccountsReceivable.objects.filter(invoice_id=invoice.id).count(), 1
        )
        account = AccountsReceivable.objects.get(invoice_id=invoice.id)
        self.assertEqual(account.order_id, order.id)

    def test_approved_expense_creates_one_payable(self):
        expense = Expense.objects.create(
            code="EXP-AP-SEARCH-002",
            subject_id=1,
            admin_id=self.user.id,
            cost="120.00",
            expense_time=1788307200,
            create_time=1788307200,
            check_status=FinanceStatus.EXPENSE_CHECK_APPROVED,
        )

        account = FinanceLinkageService.ensure_expense_payable(expense)

        self.assertIsNotNone(account)
        self.assertEqual(account.expense_id, expense.id)
        self.assertEqual(account.amount, Decimal("120.00"))
        self.assertEqual(AccountsPayable.objects.filter(expense_id=expense.id).count(), 1)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class ReceivableAgingReportTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-aging-user",
            email="finance-aging@example.com",
            password="password123",
            is_superuser=True,
        )
        self.client.force_login(
            self.user, backend="apps.user.auth_backend.AdminAuthBackend"
        )
        self.customer = Customer.objects.create(
            name="账龄测试客户", belong_uid=self.user.id, admin_id=self.user.id, delete_time=0
        )
        self.order = CustomerOrder.objects.create(
            customer=self.customer,
            order_number="ORD-AGING-001",
            product_name="账龄订单",
            amount="1000.00",
            order_date=date(2026, 9, 1),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
            order_type="sales",
        )
        AccountsReceivable.objects.filter(order_id=self.order.id).delete()
        self.receivable = AccountsReceivable.objects.create(
            code="AR-AGING-001",
            customer_id=self.customer.id,
            order_id=self.order.id,
            amount=Decimal("1000.00"),
            received_amount=Decimal("400.00"),
            due_date=date(2026, 10, 1),
            status="partial",
        )

    def test_receipts_are_bucketed_by_arrival_date_and_open_balance_by_report_date(self):
        Income.objects.create(
            order_id=self.order.id,
            amount=Decimal("100.00"),
            income_date="2026-10-05 10:00:00",
        )
        Income.objects.create(
            order_id=self.order.id,
            amount=Decimal("300.00"),
            income_date="2026-10-12 10:00:00",
        )

        result = build_receivable_aging_context(date(2026, 10, 20))

        self.assertEqual(result["totals"]["over_15"]["outstanding"], Decimal("600.00"))
        self.assertEqual(result["totals"]["days_1_7"]["received"], Decimal("100.00"))
        self.assertEqual(result["totals"]["days_8_15"]["received"], Decimal("300.00"))
        self.assertEqual(result["rows"][0]["bucket"], "over_15")

    def test_receivables_without_due_date_are_visible_but_excluded_from_age_totals(self):
        AccountsReceivable.objects.create(
            code="AR-AGING-NODUE",
            customer_id=self.customer.id,
            amount=Decimal("250.00"),
            received_amount=Decimal("0.00"),
        )

        result = build_receivable_aging_context(date(2026, 10, 20))

        self.assertEqual(result["missing_due_count"], 1)
        self.assertEqual(result["missing_due_total"], Decimal("250.00"))
        self.assertEqual(
            sum((item["outstanding"] for item in result["totals"].values()), Decimal("0")),
            Decimal("600.00"),
        )

    def test_aging_page_and_date_bucket_filter_are_available(self):
        page = self.client.get("/finance/advanced/receivable/aging/")
        filtered = self.client.get(
            "/finance/advanced/receivable/datalist/",
            {"as_of_date": "2026-10-20", "aging_bucket": "over_15"},
        )

        self.assertEqual(page.status_code, 200)
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.json()["count"], 1)
        self.assertEqual(filtered.json()["data"][0]["aging_bucket_label"], "逾期15天以上")

    def test_invalid_report_date_is_rejected(self):
        response = self.client.get(
            "/finance/advanced/receivable/datalist/", {"as_of_date": "not-a-date"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], 1)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinanceDueReminderTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_superuser(
            username="finance-due-reminder-user",
            email="finance-due-reminder@example.com",
            password="password123",
        )

    def test_due_receivable_and_payable_notify_their_responsible_users_once_per_stage(self):
        customer_owner = Admin.objects.create_user(
            username="finance-due-customer-owner", password="password123", status=1,
        )
        purchase_owner = Admin.objects.create_user(
            username="finance-due-purchase-owner", password="password123", status=1,
        )
        customer = Customer.objects.create(
            name="到期提醒客户", principal=customer_owner, belong_uid=customer_owner.id,
            admin_id=self.user.id, delete_time=0,
        )
        supplier = Supplier.objects.create(
            name="到期提醒供应商", code="SUP-DUE-001",
            contact_person="联系人", contact_phone="13800000000",
        )
        purchase_order = PurchaseOrder.objects.create(
            code="PO-DUE-001", supplier=supplier, creator=purchase_owner,
            order_date=date(2026, 10, 1),
        )
        receivable = AccountsReceivable.objects.create(
            code="AR-DUE-001", customer_id=customer.id, amount=Decimal("100.00"),
            received_amount=Decimal("25.00"), due_date=date(2026, 11, 2),
        )
        payable = AccountsPayable.objects.create(
            code="AP-DUE-001", supplier_id=supplier.id,
            purchase_order_id=purchase_order.id, amount=Decimal("80.00"),
            paid_amount=Decimal("10.00"), due_date=date(2026, 11, 2),
        )

        upcoming = process_finance_due_reminders(as_of=date(2026, 10, 30))
        process_finance_due_reminders(as_of=date(2026, 10, 30))
        overdue = process_finance_due_reminders(as_of=date(2026, 11, 5))

        self.assertEqual(upcoming["notified"], 2)
        self.assertEqual(overdue["notified"], 2)
        self.assertEqual(Message.objects.count(), 4)
        self.assertTrue(
            MessageUserRelation.objects.filter(
                user=customer_owner,
                message__related_object_id=receivable.id,
                message__title__startswith="应收款即将到期",
            ).exists()
        )
        self.assertTrue(
            MessageUserRelation.objects.filter(
                user=purchase_owner,
                message__related_object_id=payable.id,
                message__title__startswith="应付款即将到期",
            ).exists()
        )
        payable_notice = Message.objects.get(
            related_object_type__startswith="finance_payable_upcoming",
            related_object_id=payable.id,
        )
        self.assertEqual(payable_notice.priority, 2)
        overdue_notice = Message.objects.get(
            related_object_type="finance_receivable_overdue_2026-11-02",
            related_object_id=receivable.id,
        )
        self.assertEqual(overdue_notice.priority, 3)
        self.assertIn("逾期 3 天", overdue_notice.content)

    def test_settled_and_fully_paid_accounts_are_not_notified(self):
        AccountsReceivable.objects.create(
            code="AR-DUE-SETTLED", customer_id=0, amount=Decimal("100.00"),
            received_amount=Decimal("0.00"), due_date=date(2026, 10, 30),
            status="settled",
        )
        AccountsPayable.objects.create(
            code="AP-DUE-PAID", supplier_id=0, amount=Decimal("100.00"),
            paid_amount=Decimal("100.00"), due_date=date(2026, 10, 30),
        )

        result = process_finance_due_reminders(as_of=date(2026, 10, 30))

        self.assertEqual(result["notified"], 0)
        self.assertEqual(Message.objects.count(), 0)

    def test_open_account_without_active_recipient_is_skipped(self):
        self.user.status = 0
        self.user.save(update_fields=["status"])
        customer = Customer.objects.create(
            name="停用负责人客户", principal=self.user, belong_uid=self.user.id,
            admin_id=self.user.id, delete_time=0,
        )
        AccountsReceivable.objects.create(
            code="AR-DUE-NORECIPIENT", customer_id=customer.id,
            amount=Decimal("100.00"), due_date=date(2026, 10, 30),
        )

        result = process_finance_due_reminders(as_of=date(2026, 10, 30))

        self.assertEqual(result["notified"], 0)
        self.assertEqual(Message.objects.count(), 0)


class FinanceInvoiceFormTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-invoice-form-user",
            email="finance-invoice-form@example.com",
            password="password123",
            name="发票表单测试员",
        )
        self.customer = Customer.objects.create(
            name="发票客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )

    def test_invoice_supplemental_fields_are_optional(self):
        form = InvoiceForm()

        for field_name in (
            "invoice_phone",
            "invoice_address",
            "invoice_bank",
            "invoice_account",
            "remark",
        ):
            with self.subTest(field_name=field_name):
                self.assertFalse(form.fields[field_name].required)

        form = InvoiceForm(data={
            "code": "INV-OPTIONAL-001",
            "customer_id": str(self.customer.id),
            "contract_id": "0",
            "project_id": "0",
            "amount": "100.00",
            "invoice_type": "1",
            "invoice_title": "测试公司",
            "invoice_tax": "91330000000000000X",
            "invoice_phone": "",
            "invoice_address": "",
            "invoice_bank": "",
            "invoice_account": "",
            "remark": "",
        })

        self.assertTrue(form.is_valid(), form.errors)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinanceLinkageIntegrityTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-integrity-user",
            email="finance-integrity@example.com",
            password="password123",
            name="财务一致性测试员",
            is_superuser=True,
        )
        self.customer = Customer.objects.create(
            name="一致性客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.other_customer = Customer.objects.create(
            name="其他客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.sales_order = CustomerOrder.objects.create(
            customer=self.customer,
            order_number="ORD-INTEGRITY-SALES",
            product_name="销售业务",
            amount="1000.00",
            order_date=date(2026, 8, 1),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
            order_type="sales",
        )
        self.invoice = Invoice.objects.create(
            code="INV-INTEGRITY-001",
            customer_id=self.customer.id,
            amount="1000.00",
            admin_id=self.user.id,
            invoice_type=2,
            invoice_title=self.customer.name,
            create_time=1788220800,
        )
        AccountsReceivable.objects.filter(order_id=self.sales_order.id).delete()

    def test_invoice_form_rejects_mismatched_customer_and_contract(self):
        from apps.customer.models import CustomerContract

        contract = CustomerContract.objects.create(
            customer=self.other_customer,
            contract_number="HT-INTEGRITY-001",
            name="其他客户合同",
            amount="1000.00",
            sign_date=date(2026, 8, 1),
            create_user=self.user,
            delete_time=0,
        )
        form = InvoiceForm(data={
            "code": "INV-INTEGRITY-002",
            "customer_id": str(self.customer.id),
            "contract_id": str(contract.id),
            "project_id": "0",
            "amount": "100.00",
            "invoice_type": "2",
            "invoice_title": "一致性客户",
            "invoice_tax": "",
        })

        self.assertFalse(form.is_valid())
        self.assertIn("合同客户", "".join(form.non_field_errors()))

    def test_income_cannot_exceed_invoice_remaining_amount(self):
        IncomeService.create_income({
            "invoice_id": self.invoice.id,
            "amount": "700.00",
            "income_date": datetime(2026, 8, 2, 10, 0),
        })

        with self.assertRaisesMessage(ValueError, "发票剩余待回款"):
            IncomeService.create_income({
                "invoice_id": self.invoice.id,
                "amount": "400.00",
                "income_date": datetime(2026, 8, 3, 10, 0),
            })

    def test_income_rejects_invoice_and_order_from_different_customers(self):
        other_order = CustomerOrder.objects.create(
            customer=self.other_customer,
            order_number="ORD-INTEGRITY-OTHER",
            product_name="其他业务",
            amount="1000.00",
            order_date=date(2026, 8, 1),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
            order_type="sales",
        )

        with self.assertRaisesMessage(ValueError, "发票与销售订单客户不一致"):
            IncomeService.create_income({
                "invoice_id": self.invoice.id,
                "order_id": other_order.id,
                "amount": "100.00",
                "income_date": datetime(2026, 8, 2, 10, 0),
            })

    def test_verify_rejects_duplicate_invoice_allocation(self):
        income = IncomeService.create_income({
            "amount": "600.00",
            "income_date": datetime(2026, 8, 2, 10, 0),
        })
        ok, message = IncomeService.verify_income(
            income.id, [{"invoice_id": self.invoice.id, "amount": "600.00"}]
        )
        self.assertTrue(ok, message)

        ok, message = IncomeService.verify_income(
            income.id, [{"invoice_id": self.invoice.id, "amount": "1.00"}]
        )
        self.assertFalse(ok)
        self.assertIn("已经核销", message)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.enter_amount, Decimal("600.00"))

    def test_payment_cannot_exceed_purchase_order_remaining_amount(self):
        supplier = Supplier.objects.create(
            name="一致性供应商", code="SUP-INTEGRITY-001", is_active=True
        )
        purchase_order = CustomerOrder.objects.create(
            customer=self.customer,
            supplier=supplier,
            order_number="ORD-INTEGRITY-PURCHASE",
            product_name="采购业务",
            amount="300.00",
            order_date=date(2026, 8, 1),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
            order_type="purchase",
        )
        PaymentService.create_payment(
            {
                "order_id": purchase_order.id,
                "amount": "200.00",
                "payment_date": datetime(2026, 8, 2, 10, 0),
            },
            self.user,
        )
        with self.assertRaisesMessage(ValueError, "采购订单剩余应付"):
            PaymentService.create_payment(
                {
                    "order_id": purchase_order.id,
                    "amount": "101.00",
                    "payment_date": datetime(2026, 8, 3, 10, 0),
                },
                self.user,
            )

    def test_payment_form_uses_business_selectors(self):
        form = PaymentForm()
        for field_name in (
            "customer_id",
            "order_id",
            "purchase_order_id",
            "purchase_contract_id",
            "project_id",
        ):
            self.assertEqual(form.fields[field_name].widget.__class__.__name__, "Select")

    def test_inventory_purchase_order_payment_updates_payable(self):
        supplier = Supplier.objects.create(
            name="库存采购供应商", code="SUP-INVENTORY-FINANCE-001",
            contact_person="联系人", contact_phone="13800000000",
        )
        purchase_order = PurchaseOrder.objects.create(
            code="PO-FINANCE-001",
            supplier=supplier,
            total_amount="500.00",
            order_date=date(2026, 8, 1),
            creator=self.user,
        )
        payable = FinanceLinkageService.ensure_purchase_order_payable(purchase_order)
        self.assertEqual(payable.purchase_order_id, purchase_order.id)
        self.assertEqual(payable.amount, Decimal("500.00"))

        payment = PaymentService.create_payment(
            {
                "purchase_order_id": purchase_order.id,
                "amount": "200.00",
                "payment_date": datetime(2026, 8, 2, 10, 0),
            },
            self.user,
        )
        payable.refresh_from_db()
        self.assertEqual(payable.paid_amount, Decimal("200.00"))
        self.assertEqual(payable.status, "partial")

        payment.delete()
        FinanceLinkageService.apply_payment_to_purchase_order(payment)
        payable.refresh_from_db()
        self.assertEqual(payable.paid_amount, Decimal("0.00"))
        self.assertEqual(payable.status, "pending")

    def test_purchase_due_dates_follow_explicit_terms_and_never_assume_thirty_days(self):
        supplier = Supplier.objects.create(
            name="到期日供应商", code="SUP-DUE-DATE-001",
            contact_person="联系人", contact_phone="13800000000",
        )
        purchase_order = PurchaseOrder.objects.create(
            code="PO-DUE-DATE-001", supplier=supplier, total_amount="500.00",
            order_date=date(2026, 8, 1), payment_due_date=date(2026, 9, 20),
            creator=self.user,
        )
        payable = FinanceLinkageService.ensure_purchase_order_payable(purchase_order)
        self.assertEqual(payable.due_date, date(2026, 9, 20))
        purchase_order.payment_due_date = None
        purchase_order.save(update_fields=["payment_due_date"])
        payable = FinanceLinkageService.ensure_purchase_order_payable(purchase_order)
        self.assertIsNone(payable.due_date)

        purchase_contract = Purchase.objects.create(
            name="未约定日期采购合同", code="PURCHASE-NO-DUE-DATE-001",
            amount="420.00", sign_time=date(2026, 8, 1), start_time=date(2026, 8, 1),
            end_time=date(2026, 9, 1), admin=self.user,
        )
        payable = FinanceLinkageService.ensure_purchase_contract_payable(purchase_contract)
        self.assertIsNone(payable.due_date)

        purchase_contract.payment_due_date = date(2026, 10, 15)
        purchase_contract.save(update_fields=["payment_due_date"])
        payable = FinanceLinkageService.ensure_purchase_contract_payable(purchase_contract)
        self.assertEqual(payable.due_date, date(2026, 10, 15))

    def test_payable_form_uses_inventory_purchase_order_and_prefills_amount(self):
        supplier = Supplier.objects.create(
            name="应付选择供应商", code="SUP-PAYABLE-FORM-001",
            contact_person="联系人", contact_phone="13800000000",
        )
        purchase_order = PurchaseOrder.objects.create(
            code="PO-PAYABLE-FORM-001",
            supplier=supplier,
            total_amount="760.00",
            order_date=date(2026, 8, 1),
            creator=self.user,
        )
        form = AccountsPayableForm(data={
            "code": "AP-PO-FORM-001",
            "supplier_id": "",
            "order_id": "",
            "purchase_order_id": str(purchase_order.id),
            "expense_id": "",
            "amount": "",
            "paid_amount": "0.00",
            "due_date": "",
            "status": "pending",
            "remark": "库存采购应付",
        })
        self.assertTrue(form.is_valid(), form.errors)
        payable = form.save(commit=False)
        self.assertEqual(payable.purchase_order_id, purchase_order.id)
        self.assertEqual(payable.supplier_id, supplier.id)
        self.assertEqual(payable.amount, Decimal("760.00"))

    def test_purchase_contract_payment_updates_payable(self):
        purchase_contract = Purchase.objects.create(
            name="采购合同付款测试",
            code="PURCHASE-CONTRACT-FINANCE-001",
            amount="420.00",
            sign_time=date(2026, 8, 1),
            start_time=date(2026, 8, 1),
            end_time=date(2026, 9, 1),
            admin=self.user,
        )
        payable = FinanceLinkageService.ensure_purchase_contract_payable(
            purchase_contract
        )
        self.assertEqual(payable.purchase_contract_id, purchase_contract.id)
        self.assertEqual(payable.amount, Decimal("420.00"))

        payment = PaymentService.create_payment(
            {
                "purchase_contract_id": purchase_contract.id,
                "amount": "120.00",
                "payment_date": datetime(2026, 8, 2, 10, 0),
            },
            self.user,
        )
        payable.refresh_from_db()
        self.assertEqual(payable.paid_amount, Decimal("120.00"))
        self.assertEqual(payable.status, "partial")



@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinanceInvoiceRequestWorkflowTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-workflow-user",
            email="finance-workflow@example.com",
            password="password123",
            name="财务流程测试员",
            is_superuser=True,
        )
        self.client.force_login(
            self.user, backend="apps.user.auth_backend.AdminAuthBackend"
        )
        session = self.client.session
        session["admin_id"] = self.user.id
        session["admin_name"] = self.user.name or self.user.username
        session["admin_username"] = self.user.username
        session.save()

        self.customer = Customer.objects.create(
            name="流程客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.order = CustomerOrder.objects.create(
            customer=self.customer,
            order_number="ORD-FIN-001",
            product_name="实施服务",
            amount="8888.00",
            order_date=date(2026, 7, 7),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
        )
        warehouse = Warehouse.objects.create(name="开票测试仓", code="WH-INV-WORKFLOW")
        contract = Contract.objects.create(
            code="CT-INV-WORKFLOW", name="已回签销售合同", customer=self.customer.name,
            customer_id=self.customer.id, check_status=2, sign_time=1751875200,
            scan_file="contract_scans/signed.pdf",
        )
        sales_order = SalesOrder.objects.create(
            code="SO-INV-WORKFLOW", order_type="contract", customer=self.customer,
            warehouse=warehouse, contract=contract, order_date=date(2026, 7, 7),
            total_amount="3000.00",
        )
        self.delivery_note = DeliveryNote.objects.create(
            code="DN-INV-WORKFLOW", sales_order=sales_order, customer=self.customer,
            status="delivered", total_amount="3000.00",
            customer_receipt_file="delivery_receipts/signed.pdf",
            customer_receipt_date=date(2026, 7, 8),
        )
        self.invoice_request = InvoiceRequest.objects.create(
            order_id=self.order.id,
            applicant_id=self.user.id,
            department_id=0,
            amount="1888.00",
            invoice_type=2,
            invoice_title="流程客户开票抬头",
            tax_number="TAX-001",
            reason="项目阶段验收申请开票",
            delivery_note=self.delivery_note,
            status="pending",
            create_time=1751875200,
        )

    def test_invoice_request_list_json_returns_resolved_business_fields(self):
        response = self.client.get("/finance/invoice-request/datalist/")
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["code"], 0)
        self.assertEqual(payload["count"], 1)
        row = payload["data"][0]
        self.assertEqual(row["order_number"], "ORD-FIN-001")
        self.assertEqual(row["customer_name"], "流程客户")
        self.assertEqual(row["invoice_title"], "流程客户开票抬头")
        self.assertEqual(row["invoice_type_display"], "普通发票")
        self.assertEqual(row["applicant"], self.user.name)
        self.assertEqual(row["status_display"], "待审核")

    def test_invoice_request_detail_page_exists(self):
        response = self.client.get(
            f"/finance/invoice-request/detail/{self.invoice_request.id}/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "流程客户开票抬头")
        self.assertContains(response, "ORD-FIN-001")

    def test_invoice_request_approval_endpoint_approves_pending_request(self):
        response = self.client.post(
            "/finance/invoice-request/approval/",
            data='{"request_id": %s, "action": "approved", "comment": "同意开票"}'
            % self.invoice_request.id,
            content_type="application/json",
        )
        payload = response.json()

        self.invoice_request.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["code"], 0)
        self.assertEqual(self.invoice_request.status, "invoiced")
        self.assertGreater(self.invoice_request.invoice_id, 0)

    def test_invoice_request_approval_links_invoice_to_order_customer(self):
        response = self.client.post(
            "/finance/invoice-request/approval/",
            data='{"request_id": %s, "action": "approved", "comment": "同意开票"}'
            % self.invoice_request.id,
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.invoice_request.refresh_from_db()
        invoice = Invoice.objects.get(id=self.invoice_request.invoice_id)
        self.assertEqual(invoice.customer_id, self.customer.id)
        self.assertEqual(invoice.remark, "项目阶段验收申请开票")
        self.delivery_note.refresh_from_db()
        self.assertEqual(self.delivery_note.invoice_status, "partial")

    def test_invoice_approval_requires_receipt_confirmation_and_caps_partial_total(self):
        self.delivery_note.customer_receipt_file = ""
        self.delivery_note.save(update_fields=["customer_receipt_file"])
        response = self.client.post(
            "/finance/invoice-request/approval/",
            data=json.dumps({"request_id": self.invoice_request.id, "action": "approved"}),
            content_type="application/json",
        )
        self.assertEqual(response.json()["code"], 1)
        self.assertEqual(Invoice.objects.filter(customer_id=self.customer.id).count(), 0)

        self.delivery_note.customer_receipt_file = "delivery_receipts/signed.pdf"
        self.delivery_note.save(update_fields=["customer_receipt_file"])
        self.invoice_request.amount = Decimal("3000.01")
        self.invoice_request.save(update_fields=["amount"])
        response = self.client.post(
            "/finance/invoice-request/approval/",
            data=json.dumps({"request_id": self.invoice_request.id, "action": "approved"}),
            content_type="application/json",
        )
        self.assertEqual(response.json()["code"], 1)
        self.assertEqual(Invoice.objects.filter(customer_id=self.customer.id).count(), 0)

    def test_invoice_approval_rejects_unsigned_contract_and_customer_mismatch(self):
        contract = self.delivery_note.sales_order.contract
        contract.sign_time = 0
        contract.scan_file = ""
        contract.save(update_fields=["sign_time", "scan_file"])
        response = self.client.post(
            "/finance/invoice-request/approval/",
            data=json.dumps({"request_id": self.invoice_request.id, "action": "approved"}),
            content_type="application/json",
        )
        self.assertEqual(response.json()["code"], 1)
        self.assertEqual(Invoice.objects.count(), 0)

        contract.sign_time = 1751875200
        contract.scan_file = "contract_scans/signed.pdf"
        contract.save(update_fields=["sign_time", "scan_file"])
        other_customer = Customer.objects.create(
            name="其他流程客户", belong_uid=self.user.id, admin_id=self.user.id, delete_time=0,
        )
        self.delivery_note.customer = other_customer
        self.delivery_note.save(update_fields=["customer"])
        response = self.client.post(
            "/finance/invoice-request/approval/",
            data=json.dumps({"request_id": self.invoice_request.id, "action": "approved"}),
            content_type="application/json",
        )
        self.assertEqual(response.json()["code"], 1)
        self.assertEqual(Invoice.objects.count(), 0)

    def test_invoice_approval_rejects_unsupported_action(self):
        response = self.client.post(
            "/finance/invoice-request/approval/",
            data=json.dumps({"request_id": self.invoice_request.id, "action": "invoiced"}),
            content_type="application/json",
        )
        self.assertEqual(response.json()["code"], 1)
        self.invoice_request.refresh_from_db()
        self.assertEqual(self.invoice_request.status, "pending")


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinanceInvoiceStatusWorkflowTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-invoice-status-user",
            email="finance-invoice-status@example.com",
            password="password123",
            name="发票状态测试员",
            is_superuser=True,
        )
        self.client.force_login(
            self.user, backend="apps.user.auth_backend.AdminAuthBackend"
        )
        self.invoice = Invoice.objects.create(
            code="INV-STATUS-001",
            amount=Decimal("100.00"),
            invoice_title="状态测试发票",
            create_time=1751875200,
        )

    def test_invoice_status_endpoint_issues_invoice(self):
        response = self.client.post(
            "/finance/invoice/status/",
            data=json.dumps({"id": self.invoice.id, "action": "issue"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], 0)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.open_status, 1)
        self.assertEqual(self.invoice.open_admin_id, self.user.id)
        self.assertGreater(self.invoice.open_time, 0)

    def test_invoice_status_endpoint_voids_issued_invoice_only(self):
        self.invoice.open_status = 1
        self.invoice.open_time = 1751875200
        self.invoice.save(update_fields=["open_status", "open_time"])

        response = self.client.post(
            "/finance/invoice/status/",
            data=json.dumps({"id": self.invoice.id, "action": "void"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], 0)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.open_status, 2)

    def test_invoice_status_endpoint_rejects_invalid_transition(self):
        response = self.client.post(
            "/finance/invoice/status/",
            data=json.dumps({"id": self.invoice.id, "action": "void"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], 1)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.open_status, 0)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinancePaymentAndExpenseWorkflowTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix="dtcall-finance-payment-")
        self.media_override = override_settings(MEDIA_ROOT=self.media_root)
        self.media_override.enable()
        self.user = Admin.objects.create_user(
            username="finance-payment-user",
            email="finance-payment@example.com",
            password="password123",
            name="财务付款测试员",
            is_superuser=True,
        )
        self.client.force_login(
            self.user, backend="apps.user.auth_backend.AdminAuthBackend"
        )
        self.customer = Customer.objects.create(
            name="付款客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.expense = Expense.objects.create(
            code="BX20260707001",
            subject_id=1,
            admin_id=self.user.id,
            did=0,
            project_id=0,
            cost="500.00",
            income_month=202607,
            expense_time=1751846400,
            check_status=FinanceStatus.EXPENSE_CHECK_APPROVED,
            pay_status=FinanceStatus.PAY_STATUS_PENDING,
            create_time=1751875200,
        )

    def test_payment_list_json_includes_relation_summary(self):
        Payment.objects.create(
            customer_id=self.customer.id,
            amount="300.00",
            payment_date="2026-07-07 12:00:00",
            create_time=1751880000,
        )

        response = self.client.get("/finance/payment/datalist/")
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["code"], 0)
        self.assertEqual(payload["count"], 1)
        row = payload["data"][0]
        self.assertEqual(row["customer_id"], self.customer.id)
        self.assertIn("客户：付款客户", row["relation_summary"])

    def test_payment_service_marks_approved_expense_as_paid(self):
        payment = PaymentService.create_payment(
            {
                "expense_id": self.expense.id,
                "amount": "500.00",
                "payment_date": "2026-07-07 13:00:00",
                "remark": "打款完成",
            },
            self.user,
        )

        self.expense.refresh_from_db()

        self.assertEqual(payment.expense_id, self.expense.id)
        self.assertEqual(self.expense.pay_status, FinanceStatus.PAY_STATUS_PAID)
        self.assertEqual(self.expense.pay_admin_id, self.user.id)

    def test_reimbursement_legacy_view_and_edit_routes_exist(self):
        detail_response = self.client.get(f"/finance/reimbursement/view/{self.expense.id}/")
        edit_response = self.client.get(f"/finance/reimbursement/edit/{self.expense.id}/")

        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(edit_response.status_code, 200)

    def test_payment_form_uses_the_authenticated_disk_upload_endpoint(self):
        response = self.client.get("/finance/payment/add/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'url: "/disk/upload/"')

    def test_payment_attachment_upload_creates_owned_disk_file(self):
        response = self.client.post(
            "/disk/upload/",
            {"file": SimpleUploadedFile("payment-proof.pdf", b"payment proof")},
        )
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["code"], 0)
        self.assertTrue(
            DiskFile.objects.filter(
                id=payload["data"]["id"],
                owner=self.user,
                original_name="payment-proof.pdf",
            ).exists()
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinanceAutoBankTransactionTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-bank-user",
            email="finance-bank@example.com",
            password="password123",
            name="银行流水测试员",
            is_superuser=True,
        )
        self.account = FinanceAccount.objects.create(
            name="招商银行基本户",
            account_type="bank",
            bank_name="招商银行",
            account_no="6222000000001",
            current_balance=Decimal("1000.00"),
            opening_balance=Decimal("1000.00"),
            status="active",
            create_time=1751875200,
        )
        self.customer = Customer.objects.create(
            name="自动流水客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.invoice = Invoice.objects.create(
            code="INV-BANK-001",
            customer_id=self.customer.id,
            amount=Decimal("500.00"),
            admin_id=self.user.id,
            invoice_type=2,
            invoice_title="自动流水客户",
            create_time=1751875200,
        )

    def test_income_creation_auto_generates_bank_transaction(self):
        income = IncomeService.create_income(
            {
                "invoice_id": self.invoice.id,
                "account_id": self.account.id,
                "amount": "500.00",
                "income_date": datetime(2026, 7, 7, 9, 0, 0),
                "remark": "银行回款",
            }
        )

        transaction = BankTransaction.objects.get(
            related_type="income", related_id=income.id
        )
        self.account.refresh_from_db()

        self.assertEqual(transaction.account_id, self.account.id)
        self.assertEqual(transaction.direction, "in")
        self.assertEqual(transaction.amount, Decimal("500.00"))
        self.assertEqual(transaction.counterparty, "自动流水客户")
        self.assertEqual(transaction.match_status, "matched")
        self.assertEqual(self.account.current_balance, Decimal("1500.00"))

    def test_payment_creation_auto_generates_bank_transaction(self):
        payment = PaymentService.create_payment(
            {
                "customer_id": self.customer.id,
                "account_id": self.account.id,
                "amount": "200.00",
                "payment_date": datetime(2026, 7, 7, 10, 0, 0),
                "remark": "对外付款",
            },
            self.user,
        )

        transaction = BankTransaction.objects.get(
            related_type="payment", related_id=payment.id
        )
        self.account.refresh_from_db()

        self.assertEqual(transaction.account_id, self.account.id)
        self.assertEqual(transaction.direction, "out")
        self.assertEqual(transaction.amount, Decimal("200.00"))
        self.assertEqual(transaction.counterparty, "自动流水客户")
        self.assertEqual(transaction.match_status, "matched")
        self.assertEqual(self.account.current_balance, Decimal("800.00"))


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinancePaymentEditWorkflowTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-payment-edit-user",
            email="finance-payment-edit@example.com",
            password="password123",
            name="付款编辑测试员",
            is_superuser=True,
        )
        self.client.force_login(
            self.user, backend="apps.user.auth_backend.AdminAuthBackend"
        )
        self.customer = Customer.objects.create(
            name="付款编辑客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.source_account = FinanceAccount.objects.create(
            name="付款编辑源账户",
            account_type="bank",
            bank_name="测试银行",
            account_no="6222000000011",
            current_balance=Decimal("1000.00"),
            opening_balance=Decimal("1000.00"),
            status="active",
            create_time=1751875200,
        )

        self.target_account = FinanceAccount.objects.create(
            name="付款编辑目标账户",
            account_type="bank",
            bank_name="测试银行",
            account_no="6222000000012",
            current_balance=Decimal("500.00"),
            opening_balance=Decimal("500.00"),
            status="active",
            create_time=1751875200,
        )
        self.payment = PaymentService.create_payment(
            {
                "customer_id": self.customer.id,
                "account_id": self.source_account.id,
                "amount": "200.00",
                "payment_date": "2026-07-07 10:00:00",
                "file_ids": "17",
                "remark": "原付款记录",
            },
            self.user,
        )

    def test_payment_edit_updates_record_and_reconciles_bank_transaction(self):
        response = self.client.post(
            f"/finance/payment/edit/{self.payment.id}/",
            {
                "expense_id": "0",
                "customer_id": str(self.customer.id),
                "order_id": "0",
                "purchase_order_id": "0",
                "purchase_contract_id": "0",
                "project_id": "0",
                "account_id": str(self.target_account.id),
                "amount": "300.00",
                "payment_date": "2026-07-08T11:30",
                "file_ids": "17,18",
                "remark": "修订后的付款记录",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.payment.refresh_from_db()
        transaction = BankTransaction.objects.get(
            related_type="payment", related_id=self.payment.id
        )
        self.source_account.refresh_from_db()
        self.target_account.refresh_from_db()

        self.assertEqual(self.payment.amount, Decimal("300.00"))
        self.assertEqual(self.payment.file_ids, "17,18")
        self.assertEqual(self.payment.remark, "修订后的付款记录")
        self.assertEqual(transaction.account_id, self.target_account.id)
        self.assertEqual(transaction.amount, Decimal("300.00"))
        self.assertEqual(self.source_account.current_balance, Decimal("1000.00"))
        self.assertEqual(self.target_account.current_balance, Decimal("200.00"))


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinanceBankImportWorkflowTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-import-user",
            email="finance-import@example.com",
            password="password123",
            name="流水导入测试员",
            is_superuser=True,
        )
        self.client.force_login(
            self.user, backend="apps.user.auth_backend.AdminAuthBackend"
        )
        session = self.client.session
        session["admin_id"] = self.user.id
        session["admin_name"] = self.user.name or self.user.username
        session["admin_username"] = self.user.username
        session.save()

        self.account = FinanceAccount.objects.create(
            name="工商银行一般户",
            account_type="bank",
            bank_name="工商银行",
            account_no="6222000000002",
            current_balance=Decimal("0"),
            opening_balance=Decimal("0"),
            status="active",
            create_time=1751875200,
        )

    def test_bank_transaction_import_auto_creates_related_records_without_duplicates(self):
        payload = {
            "account_id": self.account.id,
            "auto_create_related": True,
            "rows": [
                {
                    "transaction_no": "TXN-1001",
                    "transaction_date": "2026-07-07 09:30:00",
                    "direction": "in",
                    "amount": "3000.00",
                    "counterparty": "华北科技有限公司",
                    "customer_name": "华北科技有限公司",
                    "order_number": "ORD-IMPORT-001",
                    "contract_number": "HT-IMPORT-001",
                    "invoice_code": "INV-IMPORT-001",
                    "purpose": "项目回款",
                },
                {
                    "transaction_no": "TXN-1002",
                    "transaction_date": "2026-07-07 10:30:00",
                    "direction": "out",
                    "amount": "1200.00",
                    "counterparty": "深圳材料供应商",
                    "supplier_name": "深圳材料供应商",
                    "purpose": "采购付款",
                },
                {
                    "transaction_no": "TXN-1001",
                    "transaction_date": "2026-07-07 09:30:00",
                    "direction": "in",
                    "amount": "3000.00",
                    "counterparty": "华北科技有限公司",
                    "customer_name": "华北科技有限公司",
                    "order_number": "ORD-IMPORT-001",
                    "contract_number": "HT-IMPORT-001",
                    "invoice_code": "INV-IMPORT-001",
                    "purpose": "项目回款",
                },
            ],
        }

        response = self.client.post(
            "/finance/advanced/bank-transaction/import/",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()

        self.assertEqual(body["code"], 0)
        self.assertEqual(BankTransaction.objects.count(), 2)
        self.assertEqual(Customer.objects.filter(name="华北科技有限公司").count(), 1)
        self.assertEqual(
            CustomerContract.objects.filter(contract_number="HT-IMPORT-001").count(), 1
        )
        self.assertEqual(
            CustomerOrder.objects.filter(order_number="ORD-IMPORT-001").count(), 1
        )
        self.assertEqual(Invoice.objects.filter(code="INV-IMPORT-001").count(), 1)
        self.assertEqual(Supplier.objects.filter(name="深圳材料供应商").count(), 1)
        self.assertEqual(body["data"]["created_count"], 2)
        self.assertEqual(body["data"]["skipped_count"], 1)

    def test_bank_transaction_import_page_renders_upload_controls(self):
        response = self.client.get("/finance/advanced/bank-transaction/import/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "导入银行流水")
        self.assertContains(response, 'name="file"')
        self.assertContains(response, "auto_create_related")
        self.assertContains(response, self.account.name)

    def test_bank_transaction_import_accepts_csv_upload(self):
        upload = SimpleUploadedFile(
            "bank-transaction.csv",
            (
                "transaction_no,transaction_date,direction,amount,counterparty,"
                "customer_name,order_number,contract_number,invoice_code,purpose\n"
                "TXN-CSV-001,2026-07-07 09:30:00,in,5000.00,浦东软件有限公司,"
                "浦东软件有限公司,ORD-CSV-001,HT-CSV-001,INV-CSV-001,技术服务回款\n"
            ).encode("utf-8"),
            content_type="text/csv",
        )

        response = self.client.post(
            "/finance/advanced/bank-transaction/import/",
            data={
                "account_id": str(self.account.id),
                "auto_create_related": "1",
                "file": upload,
            },
        )
        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["code"], 0)
        self.assertEqual(body["data"]["created_count"], 1)
        self.assertEqual(BankTransaction.objects.filter(transaction_no="TXN-CSV-001").count(), 1)
        self.assertEqual(Customer.objects.filter(name="浦东软件有限公司").count(), 1)
        self.assertEqual(
            CustomerContract.objects.filter(contract_number="HT-CSV-001").count(), 1
        )
        self.assertEqual(
            CustomerOrder.objects.filter(order_number="ORD-CSV-001").count(), 1
        )
        self.assertEqual(Invoice.objects.filter(code="INV-CSV-001").count(), 1)

    def test_bank_import_template_endpoint_returns_and_saves_alias_config(self):
        response = self.client.get("/finance/advanced/bank-import-template/")
        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["code"], 0)
        self.assertIn("transaction_no", body["data"]["aliases"])

        save_response = self.client.post(
            "/finance/advanced/bank-import-template/",
            data=json.dumps(
                {
                    "aliases": {
                        "transaction_no": ["自定义流水号", "流水号"],
                        "transaction_date": ["交易发生时间"],
                    }
                }
            ),
            content_type="application/json",
        )
        save_body = save_response.json()

        self.assertEqual(save_response.status_code, 200)
        self.assertEqual(save_body["code"], 0)
        config = SystemConfiguration.objects.get(key="finance_bank_import_field_aliases")
        saved_aliases = json.loads(config.value)
        self.assertIn("自定义流水号", saved_aliases["transaction_no"])
        self.assertIn("交易发生时间", saved_aliases["transaction_date"])

    def test_bank_transaction_import_uses_configured_field_aliases(self):
        SystemConfiguration.objects.create(
            key="finance_bank_import_field_aliases",
            value=json.dumps(
                {
                    "transaction_no": ["自定义流水号"],
                    "transaction_date": ["交易发生时间"],
                    "direction": ["收支标记"],
                    "amount": ["本次金额"],
                    "counterparty": ["往来户名"],
                    "customer_name": ["客户全称"],
                    "order_number": ["销售单号"],
                    "contract_number": ["商务合同号"],
                    "invoice_code": ["票据编号"],
                    "purpose": ["业务说明"],
                },
                ensure_ascii=False,
            ),
            description="银行导入字段别名配置",
            is_active=True,
        )
        upload = SimpleUploadedFile(
            "bank-transaction-custom.csv",
            (
                "自定义流水号,交易发生时间,收支标记,本次金额,往来户名,客户全称,销售单号,商务合同号,票据编号,业务说明\n"
                "TXN-CUSTOM-001,2026-07-07 16:20:00,in,8800.00,华东智造有限公司,华东智造有限公司,ORD-CUSTOM-001,HT-CUSTOM-001,INV-CUSTOM-001,定制项目回款\n"
            ).encode("utf-8"),
            content_type="text/csv",
        )

        response = self.client.post(
            "/finance/advanced/bank-transaction/import/",
            data={
                "account_id": str(self.account.id),
                "auto_create_related": "1",
                "file": upload,
            },
        )
        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["code"], 0)
        self.assertEqual(body["data"]["created_count"], 1)
        transaction = BankTransaction.objects.get(transaction_no="TXN-CUSTOM-001")
        self.assertEqual(transaction.counterparty, "华东智造有限公司")
        self.assertEqual(Customer.objects.filter(name="华东智造有限公司").count(), 1)

    def test_bank_reconciliation_import_returns_mismatches_and_detail_record(self):
        customer = Customer.objects.create(
            name="对账客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        invoice = Invoice.objects.create(
            code="INV-REC-001",
            customer_id=customer.id,
            amount=Decimal("1000.00"),
            admin_id=self.user.id,
            invoice_type=2,
            invoice_title="对账客户",
            create_time=1751875200,
        )
        IncomeService.create_income(
            {
                "invoice_id": invoice.id,
                "account_id": self.account.id,
                "amount": "1000.00",
                "income_date": datetime(2026, 7, 7, 9, 30, 0),
                "remark": "对账测试回款",
            }
        )

        response = self.client.post(
            "/finance/advanced/bank-reconciliation/import/",
            data=json.dumps(
                {
                    "account_id": self.account.id,
                    "period": "2026-07",
                    "bank_balance": "1300.00",
                    "rows": [
                        {
                            "transaction_no": "REC-001",
                            "transaction_date": "2026-07-07 09:30:00",
                            "direction": "in",
                            "amount": "1000.00",
                            "counterparty": "对账客户",
                            "invoice_code": "INV-REC-001",
                            "purpose": "回款",
                        },
                        {
                            "transaction_no": "REC-002",
                            "transaction_date": "2026-07-07 11:00:00",
                            "direction": "out",
                            "amount": "300.00",
                            "counterparty": "未知供应商",
                            "purpose": "未知付款",
                        },
                    ],
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()

        self.assertEqual(body["code"], 0)
        self.assertEqual(body["data"]["summary"]["matched_count"], 1)
        self.assertEqual(body["data"]["summary"]["mismatch_count"], 1)

        reconciliation = BankReconciliation.objects.get(id=body["data"]["reconciliation_id"])
        detail_response = self.client.get(
            f"/finance/advanced/bank-reconciliation/{reconciliation.id}/compare/"
        )
        detail = detail_response.json()

        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail["code"], 0)
        self.assertEqual(len(detail["data"]["items"]), 2)
        mismatch_item = [
            item for item in detail["data"]["items"] if item["transaction_no"] == "REC-002"
        ][0]
        self.assertEqual(mismatch_item["status"], "mismatch")
        self.assertTrue(mismatch_item["system_records"])

    def test_bank_reconciliation_import_page_renders_upload_controls(self):
        response = self.client.get("/finance/advanced/bank-reconciliation/import/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "导入银行对账")
        self.assertContains(response, 'name="file"')
        self.assertContains(response, 'name="period"')
        self.assertContains(response, 'name="bank_balance"')
        self.assertContains(response, self.account.name)

    def test_bank_reconciliation_import_accepts_csv_upload(self):
        customer = Customer.objects.create(
            name="CSV对账客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        invoice = Invoice.objects.create(
            code="INV-REC-CSV-001",
            customer_id=customer.id,
            amount=Decimal("700.00"),
            admin_id=self.user.id,
            invoice_type=2,
            invoice_title="CSV对账客户",
            create_time=1751875200,
        )
        IncomeService.create_income(
            {
                "invoice_id": invoice.id,
                "account_id": self.account.id,
                "amount": "700.00",
                "income_date": datetime(2026, 7, 7, 9, 40, 0),
                "remark": "CSV对账回款",
            }
        )
        upload = SimpleUploadedFile(
            "bank-reconciliation.csv",
            (
                "transaction_no,transaction_date,direction,amount,counterparty,invoice_code,purpose\n"
                "REC-CSV-001,2026-07-07 09:40:00,in,700.00,CSV对账客户,INV-REC-CSV-001,回款\n"
                "REC-CSV-002,2026-07-07 12:00:00,out,200.00,未知对方,,手续费\n"
            ).encode("utf-8"),
            content_type="text/csv",
        )

        response = self.client.post(
            "/finance/advanced/bank-reconciliation/import/",
            data={
                "account_id": str(self.account.id),
                "period": "2026-07",
                "bank_balance": "500.00",
                "file": upload,
            },
        )
        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["code"], 0)
        self.assertEqual(body["data"]["summary"]["matched_count"], 1)
        self.assertEqual(body["data"]["summary"]["mismatch_count"], 1)
        reconciliation = BankReconciliation.objects.get(id=body["data"]["reconciliation_id"])
        self.assertEqual(reconciliation.period, "2026-07")


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinanceCrossModuleSyncTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-sync-user",
            email="finance-sync@example.com",
            password="password123",
            name="联动修复测试员",
            is_superuser=True,
        )
        self.customer = Customer.objects.create(
            name="联动客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.contract = CustomerContract.objects.create(
            customer=self.customer,
            contract_number="HT-SYNC-001",
            name="联动合同",
            amount=Decimal("8888.00"),
            sign_date=date(2026, 7, 7),
            status="signed",
            create_user=self.user,
            delete_time=0,
        )

    def test_customer_order_creation_auto_creates_order_finance_record(self):
        order = CustomerOrder.objects.create(
            customer=self.customer,
            contract=self.contract,
            order_number="ORD-SYNC-001",
            product_name="联动产品",
            amount=Decimal("8888.00"),
            order_date=date(2026, 7, 7),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
        )

        finance_record = OrderFinanceRecord.objects.filter(order_id=order.id).first()
        self.assertIsNotNone(finance_record)
        self.assertEqual(finance_record.total_amount, Decimal("8888.00"))


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class FinancePageSmokeTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="finance-page-user",
            email="finance-page@example.com",
            password="password123",
            name="财务页面测试员",
            is_superuser=True,
        )
        self.client.force_login(
            self.user, backend="apps.user.auth_backend.AdminAuthBackend"
        )
        session = self.client.session
        session["admin_id"] = self.user.id
        session["admin_name"] = self.user.name or self.user.username
        session["admin_username"] = self.user.username
        session.save()

        self.customer = Customer.objects.create(
            name="页面客户",
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.order = CustomerOrder.objects.create(
            customer=self.customer,
            order_number="ORD-PAGE-001",
            product_name="页面测试订单",
            amount=Decimal("1200.00"),
            order_date=date(2026, 7, 7),
            status="confirmed",
            create_user=self.user,
            delete_time=0,
        )
        self.expense = Expense.objects.create(
            code="BXPAGE001",
            subject_id=1,
            admin_id=self.user.id,
            did=0,
            project_id=0,
            cost="120.00",
            income_month=202607,
            expense_time=1751846400,
            create_time=1751875200,
        )
        self.invoice = Invoice.objects.create(
            code="INV-PAGE-001",
            customer_id=self.customer.id,
            amount=Decimal("1200.00"),
            admin_id=self.user.id,
            invoice_type=2,
            invoice_title="页面客户",
            create_time=1751875200,
        )
        self.invoice_request = InvoiceRequest.objects.create(
            order_id=self.order.id,
            applicant_id=self.user.id,
            department_id=0,
            amount="1200.00",
            invoice_type=2,
            invoice_title="页面客户",
            reason="页面测试",
            status="pending",
            create_time=1751875200,
        )
        self.account = FinanceAccount.objects.create(
            name="页面测试账户",
            account_type="bank",
            bank_name="中国银行",
            account_no="6222000000999",
            current_balance=Decimal("2000.00"),
            opening_balance=Decimal("2000.00"),
            status="active",
            create_time=1751875200,
        )
        self.payment = Payment.objects.create(
            customer_id=self.customer.id,
            amount=Decimal("320.00"),
            payment_date=datetime(2026, 7, 7, 14, 0, 0),
            create_time=1751880000,
            remark="页面测试付款",
        )
        self.income = Income.objects.create(
            invoice_id=self.invoice.id,
            amount=Decimal("600.00"),
            income_date=datetime(2026, 7, 7, 15, 0, 0),
            create_time=1751883600,
            remark="页面测试回款",
        )

    def test_finance_core_pages_render_successfully(self):
        urls = [
            "/finance/",
            "/finance/reimbursement/",
            "/finance/expense/view/%s/" % self.expense.id,
            "/finance/payment/",
            "/finance/payment/add/?expense_id=%s" % self.expense.id,
            "/finance/payment/view/%s/" % self.payment.id,
            "/finance/invoice/",
            "/finance/invoice/view/%s/" % self.invoice.id,
            "/finance/invoice/add/",
            "/finance/income/",
            "/finance/income/add/?invoice_id=%s" % self.invoice.id,
            "/finance/income/view/%s/" % self.income.id,
            "/finance/invoice-request/",
            "/finance/invoice-request/detail/%s/" % self.invoice_request.id,
            "/finance/invoice-request/add/?order_id=%s" % self.order.id,
            "/finance/order-finance/",
            "/finance/advanced/bank-transaction/",
            "/finance/advanced/bank-transaction/add/",
            "/finance/paymentreceive/",
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_expense_list_resolves_project_relation(self):
        project = Project.objects.create(
            name="页面项目 <测试>",
            code="PROJ-PAGE-001",
            manager=self.user,
            creator=self.user,
        )
        self.expense.project_id = project.id
        self.expense.save(update_fields=["project_id"])

        response = self.client.get("/finance/reimbursement/datalist/")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        row = next(item for item in payload["data"] if item["id"] == self.expense.id)
        self.assertEqual(row["project_name"], project.name)

    def test_income_add_page_shows_account_selector(self):
        response = self.client.get(f"/finance/income/add/?invoice_id={self.invoice.id}")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "页面测试账户")

    def test_receiveinvoice_list_uses_finance_module_style(self):
        response = self.client.get("/finance/receiveinvoice/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "finance-module")

    def test_expense_detail_uses_finance_module_style(self):
        response = self.client.get(f"/finance/expense/view/{self.expense.id}/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "finance-module")
        self.assertContains(response, "2025-07-07")

    def test_finance_dashboard_keeps_full_shortcut_sections(self):
        response = self.client.get("/finance/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "费用与付款")
        self.assertContains(response, "发票与回款")
        self.assertContains(response, "资金与往来")
        self.assertContains(response, "总账核算")
        self.assertContains(response, "预算与成本")
        self.assertContains(response, "资产与税务")
        self.assertContains(response, "报表分析")
        self.assertContains(response, "银行流水")

    def test_finance_statistics_pages_use_finance_module_style(self):
        urls = [
            "/finance/statistics/reimbursement/",
            "/finance/statistics/invoice/",
            "/finance/statistics/receiveinvoice/",
            "/finance/statistics/paymentreceive/",
            "/finance/statistics/payment/",
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "finance-module")
