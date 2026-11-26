"""
财务管理模块表单
仅保留与当前数据库模型一致的表单定义。
"""

import json
from datetime import datetime, timedelta
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum

from apps.contract.models import Purchase, Supplier
from apps.customer.models import Customer, CustomerContract, CustomerOrder
from apps.inventory.models import DeliveryNote, PurchaseOrder
from apps.project.models import Project

from .models import (
    Expense,
    Invoice,
    Income,
    InvoiceVerifyRecord,
    Payment,
    InvoiceRequest,
    OrderFinanceRecord,
    FinanceAccount,
    FinanceBudget,
    AccountsReceivable,
    AccountsPayable,
    BankTransaction,
    BankReconciliation,
    LedgerVoucher,
    TaxRecord,
    FixedAsset,
    CostAllocation,
    FinancialPeriodClose,
    FinancialReport,
    ChartOfAccount,
    LedgerVoucherLine,
    CashFlowPlan,
    FinancialRatio,
    ExpenseAccrual,
    FinanceStatus,
)


INVOICE_TYPE_CHOICES = [
    (1, "增值税专用发票"),
    (2, "普通发票"),
    (3, "电子发票"),
]


class OptionalRelationChoiceField(forms.ModelChoiceField):
    """Treat legacy zero IDs as an empty relation while using a real selector."""

    def to_python(self, value):
        if value in (None, "", 0, "0"):
            return None
        return super().to_python(value)


def _date_after(value, days=30):
    if not value:
        return None
    return value + timedelta(days=days)


def _timestamp_date(value):
    if not value:
        return None
    return datetime.fromtimestamp(int(value)).date()


def _relation_meta(options, **keys):
    result = {}
    for option in options:
        values = {}
        for key, value in keys.items():
            raw_value = getattr(option, value, "") or ""
            if key == "due_date":
                if hasattr(raw_value, "year"):
                    raw_value = _date_after(raw_value)
                else:
                    raw_value = _timestamp_date(raw_value)
            values[key] = str(raw_value or "")
        result[str(option.id)] = values
    return result


class ExpenseForm(forms.ModelForm):
    """报销表单"""

    project_id = OptionalRelationChoiceField(
        queryset=Project.objects.none(), required=False, empty_label="不关联项目",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )

    expense_time_input = forms.DateField(
        required=False,
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(attrs={"class": "layui-input", "type": "date"}),
    )

    class Meta:
        model = Expense
        fields = [
            "code",
            "subject_id",
            "project_id",
            "cost",
            "income_month",
            "file_ids",
            "remark",
        ]
        widgets = {
            "code": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "请输入报销编码"}
            ),
            "subject_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "报销主体ID"}
            ),
            "project_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "项目ID"}
            ),
            "cost": forms.NumberInput(
                attrs={
                    "class": "layui-input",
                    "placeholder": "报销金额",
                    "step": "0.01",
                }
            ),
            "income_month": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "入账月份，如 202604"}
            ),
            "file_ids": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "附件ID，多个用逗号分隔"}
            ),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        project_query = Q(delete_time__isnull=True)
        if self.instance and self.instance.project_id:
            project_query |= Q(id=self.instance.project_id)
        self.fields["project_id"].queryset = Project.objects.filter(project_query).order_by("-id")
        self.fields["project_id"].label_from_instance = lambda item: item.name
        if self.instance and self.instance.pk and self.instance.expense_time:
            from datetime import datetime

            self.fields["expense_time_input"].initial = datetime.fromtimestamp(
                int(self.instance.expense_time)
            ).strftime("%Y-%m-%d")

    def clean_cost(self):
        amount = self.cleaned_data["cost"]
        if amount <= 0:
            raise ValidationError("报销金额必须大于0")
        return amount

    def clean_project_id(self):
        project = self.cleaned_data.get('project_id')
        return project.pk if project else 0

    def save(self, commit=True):
        instance = super().save(commit=False)
        expense_time_input = self.cleaned_data.get("expense_time_input")
        if expense_time_input:
            import time

            instance.expense_time = int(time.mktime(expense_time_input.timetuple()))
        if commit:
            instance.save()
        return instance


class InvoiceForm(forms.ModelForm):
    """发票表单"""

    customer_id = OptionalRelationChoiceField(
        queryset=Customer.objects.none(), required=True, empty_label="请选择客户",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    contract_id = OptionalRelationChoiceField(
        queryset=CustomerContract.objects.none(), required=False, empty_label="不关联合同",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    project_id = OptionalRelationChoiceField(
        queryset=Project.objects.none(), required=False, empty_label="不关联项目",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )

    SUPPLEMENTAL_FIELDS = (
        "invoice_phone",
        "invoice_address",
        "invoice_bank",
        "invoice_account",
        "remark",
    )

    class Meta:
        model = Invoice
        fields = [
            "code",
            "customer_id",
            "contract_id",
            "project_id",
            "amount",
            "invoice_type",
            "invoice_title",
            "invoice_tax",
            "invoice_phone",
            "invoice_address",
            "invoice_bank",
            "invoice_account",
            "remark",
        ]
        widgets = {
            "code": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "请输入发票号码"}
            ),
            "customer_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "客户ID"}
            ),
            "contract_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "合同ID"}
            ),
            "project_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "项目ID"}
            ),
            "amount": forms.NumberInput(
                attrs={
                    "class": "layui-input",
                    "placeholder": "发票金额",
                    "step": "0.01",
                }
            ),
            "invoice_type": forms.Select(
                attrs={"class": "layui-input"}, choices=INVOICE_TYPE_CHOICES
            ),
            "invoice_title": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "开票抬头"}
            ),
            "invoice_tax": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "纳税人识别号"}
            ),
            "invoice_phone": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "联系电话"}
            ),
            "invoice_address": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "开户地址"}
            ),
            "invoice_bank": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "开户银行"}
            ),
            "invoice_account": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "银行账号"}
            ),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        customer_query = Q(delete_time=0)
        if self.instance and self.instance.customer_id:
            customer_query |= Q(id=self.instance.customer_id)
        self.fields["customer_id"].queryset = Customer.objects.filter(
            customer_query
        ).order_by("name", "id")
        self.fields["customer_id"].label_from_instance = lambda customer: customer.name

        contract_query = Q(delete_time=0)
        if self.instance and self.instance.contract_id:
            contract_query |= Q(id=self.instance.contract_id)
        self.fields["contract_id"].queryset = CustomerContract.objects.filter(
            contract_query
        ).select_related("customer").order_by("-sign_date", "-id")
        self.fields["contract_id"].label_from_instance = lambda contract: (
            f"{contract.contract_number} / {contract.customer.name if contract.customer_id else '未关联客户'}"
        )

        project_query = Q(delete_time__isnull=True)
        if self.instance and self.instance.project_id:
            project_query |= Q(id=self.instance.project_id)
        self.fields["project_id"].queryset = Project.objects.filter(
            project_query
        ).select_related("customer").order_by("-id")
        self.fields["project_id"].label_from_instance = lambda project: (
            f"{project.name} / {project.customer.name if project.customer_id else '未关联客户'}"
        )
        for field_name in self.SUPPLEMENTAL_FIELDS:
            self.fields[field_name].required = False

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise ValidationError("发票金额必须大于0")
        return amount

    def clean_customer_id(self):
        customer = self.cleaned_data.get("customer_id")
        if not customer:
            raise ValidationError("请选择关联客户")
        return customer.id

    def clean_contract_id(self):
        contract = self.cleaned_data.get("contract_id")
        return contract.id if contract else 0

    def clean_project_id(self):
        project = self.cleaned_data.get("project_id")
        return project.id if project else 0

    def clean(self):
        cleaned_data = super().clean()
        customer_id = cleaned_data.get("customer_id") or 0
        contract = CustomerContract.objects.filter(
            id=cleaned_data.get("contract_id") or 0
        ).first()
        project = Project.objects.filter(id=cleaned_data.get("project_id") or 0).first()
        if contract and contract.customer_id and contract.customer_id != customer_id:
            raise ValidationError("所选合同客户与发票客户不一致")
        if project and project.customer_id and project.customer_id != customer_id:
            raise ValidationError("所选项目客户与发票客户不一致")
        if contract and project and project.contract_id and project.contract_id != contract.id:
            raise ValidationError("所选项目与合同不一致")
        if self.instance and self.instance.pk:
            paid_amount = Income.objects.filter(invoice_id=self.instance.pk).exclude(
                pk=getattr(self.instance, "_editing_income_id", 0)
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0")
            if cleaned_data.get("amount") and cleaned_data["amount"] < paid_amount:
                raise ValidationError("发票金额不能小于已到账金额")
        return cleaned_data


class IncomeForm(forms.ModelForm):
    """回款表单"""

    invoice_id = OptionalRelationChoiceField(
        queryset=Invoice.objects.none(), required=False, empty_label="请选择发票",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    order_id = OptionalRelationChoiceField(
        queryset=CustomerOrder.objects.none(), required=False, empty_label="不直接关联订单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    account_id = OptionalRelationChoiceField(
        queryset=FinanceAccount.objects.none(), required=False, empty_label="不登记银行流水",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )

    class Meta:
        model = Income
        fields = ["invoice_id", "order_id", "account_id", "amount", "income_date", "file_ids", "remark"]
        widgets = {
            "invoice_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "发票ID"}
            ),
            "order_id": forms.HiddenInput(),
            "account_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "资金账户ID"}
            ),
            "amount": forms.NumberInput(
                attrs={
                    "class": "layui-input",
                    "placeholder": "回款金额",
                    "step": "0.01",
                }
            ),
            "income_date": forms.DateTimeInput(
                attrs={"class": "layui-input", "type": "datetime-local"}
            ),
            "file_ids": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "附件ID，多个用逗号分隔"}
            ),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        invoice_query = ~Q(enter_status=FinanceStatus.ENTER_STATUS_FULL)
        if self.instance and self.instance.invoice_id:
            invoice_query |= Q(id=self.instance.invoice_id)
        self.fields["invoice_id"].queryset = Invoice.objects.filter(invoice_query).order_by(
            "-create_time", "-id"
        )
        self.fields["invoice_id"].label_from_instance = lambda item: (
            f"{item.code or '#' + str(item.id)} / {item.invoice_title or '未填写抬头'} / ¥{item.amount}"
        )
        order_query = Q(order_type="sales", delete_time=0)
        if self.instance and self.instance.order_id:
            order_query |= Q(id=self.instance.order_id)
        self.fields["order_id"].queryset = CustomerOrder.objects.filter(
            order_query
        ).select_related("customer").order_by("-order_date", "-id")
        self.fields["order_id"].label_from_instance = lambda item: (
            f"{item.order_number} / {item.customer.name if item.customer_id else '未关联客户'} / ¥{item.amount}"
        )
        account_query = Q(status="active")
        if self.instance and self.instance.pk:
            account_query |= Q(id=BankTransaction.objects.filter(
                related_type="income", related_id=self.instance.pk
            ).values_list("account_id", flat=True).first() or 0)
        self.fields["account_id"].queryset = FinanceAccount.objects.filter(account_query).order_by("id")
        self.fields["account_id"].label_from_instance = lambda item: (
            f"{item.name}{' / ' + item.bank_name if item.bank_name else ''}"
        )

    def _relation_id(self, name):
        relation = self.cleaned_data.get(name)
        return relation.id if relation else 0

    def clean_invoice_id(self):
        return self._relation_id("invoice_id")

    def clean_order_id(self):
        return self._relation_id("order_id")

    def clean_account_id(self):
        return self._relation_id("account_id")

    def clean(self):
        cleaned_data = super().clean()
        invoice = Invoice.objects.filter(id=cleaned_data.get("invoice_id") or 0).first()
        order = CustomerOrder.objects.filter(id=cleaned_data.get("order_id") or 0).first()
        if invoice and order and invoice.customer_id != order.customer_id:
            raise ValidationError("所选发票与销售订单客户不一致")
        if invoice:
            linked_order_id = AccountsReceivable.objects.filter(
                invoice_id=invoice.id
            ).values_list("order_id", flat=True).first() or InvoiceRequest.objects.filter(
                invoice_id=invoice.id
            ).values_list("order_id", flat=True).first() or 0
            if linked_order_id:
                if order and order.id != linked_order_id:
                    raise ValidationError("所选发票与销售订单不一致")
                order = CustomerOrder.objects.filter(
                    id=linked_order_id, order_type="sales", delete_time=0
                ).first()
                if order:
                    cleaned_data["order_id"] = order.id
        amount = cleaned_data.get("amount") or Decimal("0")
        if invoice:
            paid = Income.objects.filter(invoice_id=invoice.id).exclude(
                pk=self.instance.pk if self.instance and self.instance.pk else 0
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0")
            if amount > invoice.amount - paid:
                raise ValidationError("回款金额不能超过发票剩余待回款")
        if order:
            received = Income.objects.filter(order_id=order.id).exclude(
                pk=self.instance.pk if self.instance and self.instance.pk else 0
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0")
            if amount > order.amount - received:
                raise ValidationError("回款金额不能超过销售订单剩余应收")
        return cleaned_data

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise ValidationError("回款金额必须大于0")
        return amount


class PaymentForm(forms.ModelForm):
    """付款表单"""

    expense_id = OptionalRelationChoiceField(
        queryset=Expense.objects.none(), required=False, empty_label="不关联报销",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    account_id = OptionalRelationChoiceField(
        queryset=FinanceAccount.objects.none(), required=False, empty_label="不登记账户流水",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    customer_id = OptionalRelationChoiceField(
        queryset=Customer.objects.none(), required=False, empty_label="仅关联客户",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    order_id = OptionalRelationChoiceField(
        queryset=CustomerOrder.objects.none(), required=False, empty_label="不关联客户订单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    purchase_order_id = OptionalRelationChoiceField(
        queryset=PurchaseOrder.objects.none(), required=False, empty_label="不关联采购订单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    purchase_contract_id = OptionalRelationChoiceField(
        queryset=Purchase.objects.none(), required=False, empty_label="不关联采购合同",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    project_id = OptionalRelationChoiceField(
        queryset=Project.objects.none(), required=False, empty_label="不关联项目",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )

    class Meta:
        model = Payment
        fields = [
            "expense_id",
            "account_id",
            "customer_id",
            "order_id",
            "purchase_order_id",
            "purchase_contract_id",
            "project_id",
            "amount",
            "payment_date",
            "file_ids",
            "remark",
        ]
        widgets = {
            "expense_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "报销ID"}
            ),
            "account_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "资金账户ID"}
            ),
            "customer_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "客户ID"}
            ),
            "order_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "订单ID"}
            ),
            "purchase_order_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "采购订单ID"}
            ),
            "purchase_contract_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "采购合同ID"}
            ),
            "project_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "项目ID"}
            ),
            "amount": forms.NumberInput(
                attrs={
                    "class": "layui-input",
                    "placeholder": "付款金额",
                    "step": "0.01",
                }
            ),
            "payment_date": forms.DateTimeInput(
                attrs={"class": "layui-input", "type": "datetime-local"}
            ),
            "file_ids": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "附件ID，多个用逗号分隔"}
            ),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        selected = {
            name: getattr(self.instance, name, 0) if self.instance and self.instance.pk else 0
            for name in (
                "expense_id", "customer_id", "order_id", "purchase_order_id",
                "purchase_contract_id", "project_id",
            )
        }
        expense_query = Q(check_status=FinanceStatus.EXPENSE_CHECK_APPROVED)
        if selected["expense_id"]:
            expense_query |= Q(id=selected["expense_id"])
        self.fields["expense_id"].queryset = Expense.objects.filter(expense_query).order_by(
            "-create_time", "-id"
        )
        self.fields["expense_id"].label_from_instance = lambda item: (
            f"{item.code or '#' + str(item.id)} / ¥{item.cost}"
        )
        account_query = Q(status="active")
        if self.instance and self.instance.pk:
            account_query |= Q(id=BankTransaction.objects.filter(
                related_type="payment", related_id=self.instance.pk
            ).values_list("account_id", flat=True).first() or 0)
        self.fields["account_id"].queryset = FinanceAccount.objects.filter(account_query).order_by("id")
        self.fields["account_id"].label_from_instance = lambda item: (
            f"{item.name}{' / ' + item.bank_name if item.bank_name else ''}"
        )
        customer_query = Q(delete_time=0)
        if selected["customer_id"]:
            customer_query |= Q(id=selected["customer_id"])
        self.fields["customer_id"].queryset = Customer.objects.filter(customer_query).order_by("name", "id")
        self.fields["customer_id"].label_from_instance = lambda item: item.name

        order_query = Q(order_type="purchase", delete_time=0)
        if selected["order_id"]:
            order_query |= Q(id=selected["order_id"])
        self.fields["order_id"].queryset = CustomerOrder.objects.filter(
            order_query
        ).select_related("customer", "supplier").order_by("-order_date", "-id")
        self.fields["order_id"].label_from_instance = lambda item: (
            f"{item.order_number} / {item.supplier.name if item.supplier_id else '未关联供应商'} / ¥{item.amount}"
        )

        purchase_order_query = Q(status__in=[1, 2, 3, 4])
        if selected["purchase_order_id"]:
            purchase_order_query |= Q(id=selected["purchase_order_id"])
        self.fields["purchase_order_id"].queryset = PurchaseOrder.objects.filter(
            purchase_order_query
        ).select_related("supplier").order_by("-order_date", "-id")
        self.fields["purchase_order_id"].label_from_instance = lambda item: (
            f"{item.code} / {item.supplier.name} / ¥{item.total_amount}"
        )

        contract_query = Q(delete_time__isnull=True)
        if selected["purchase_contract_id"]:
            contract_query |= Q(id=selected["purchase_contract_id"])
        self.fields["purchase_contract_id"].queryset = Purchase.objects.filter(
            contract_query
        ).order_by("-sign_time", "-id")
        self.fields["purchase_contract_id"].label_from_instance = lambda item: (
            f"{item.code or item.name} / ¥{item.amount}"
        )

        project_query = Q(delete_time__isnull=True)
        if selected["project_id"]:
            project_query |= Q(id=selected["project_id"])
        self.fields["project_id"].queryset = Project.objects.filter(project_query).order_by("-id")
        self.fields["project_id"].label_from_instance = lambda item: item.name

        for field_name in [
            "expense_id", "customer_id", "order_id", "purchase_order_id",
            "purchase_contract_id", "project_id", "file_ids",
        ]:
            self.fields[field_name].required = False

    def _relation_id(self, name):
        relation = self.cleaned_data.get(name)
        return relation.id if relation else 0

    def clean_expense_id(self):
        return self._relation_id("expense_id")

    def clean_account_id(self):
        return self._relation_id("account_id")

    def clean_customer_id(self):
        return self._relation_id("customer_id")

    def clean_order_id(self):
        return self._relation_id("order_id")

    def clean_purchase_order_id(self):
        return self._relation_id("purchase_order_id")

    def clean_purchase_contract_id(self):
        return self._relation_id("purchase_contract_id")

    def clean_project_id(self):
        return self._relation_id("project_id")

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise ValidationError("付款金额必须大于0")
        return amount

    def clean(self):
        cleaned_data = super().clean()
        relation_values = [
            cleaned_data.get("expense_id"),
            cleaned_data.get("customer_id"),
            cleaned_data.get("order_id"),
            cleaned_data.get("purchase_order_id"),
            cleaned_data.get("purchase_contract_id"),
            cleaned_data.get("project_id"),
        ]
        if not any(value for value in relation_values if value):
            raise ValidationError("至少关联一项业务对象")
        order = CustomerOrder.objects.filter(id=cleaned_data.get("order_id") or 0).first()
        customer = Customer.objects.filter(id=cleaned_data.get("customer_id") or 0).first()
        purchase_order = PurchaseOrder.objects.filter(
            id=cleaned_data.get("purchase_order_id") or 0
        ).first()
        purchase_contract = Purchase.objects.filter(
            id=cleaned_data.get("purchase_contract_id") or 0
        ).first()
        project = Project.objects.filter(id=cleaned_data.get("project_id") or 0).first()
        if order:
            if order.order_type != "purchase":
                raise ValidationError("销售订单请登记回款，不能登记付款")
            if customer and order.customer_id != customer.id:
                raise ValidationError("所选客户与采购订单客户不一致")
            if purchase_order and order.supplier_id and purchase_order.supplier_id != order.supplier_id:
                raise ValidationError("采购订单与客户采购订单供应商不一致")
        if purchase_contract and project and purchase_contract.project_id:
            if purchase_contract.project_id != project.id:
                raise ValidationError("采购合同与项目不一致")
        if project and customer and project.customer_id and project.customer_id != customer.id:
            raise ValidationError("所选项目与客户不一致")
        return cleaned_data


class InvoiceRequestForm(forms.ModelForm):
    """开票申请表单"""

    order_id = OptionalRelationChoiceField(
        queryset=CustomerOrder.objects.none(), required=False, empty_label="不关联旧版订单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    delivery_note = forms.ModelChoiceField(
        queryset=DeliveryNote.objects.none(), required=True, empty_label="请选择送货单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
        label="关联送货单",
    )

    class Meta:
        model = InvoiceRequest
        fields = [
            "order_id",
            "delivery_note",
            "amount",
            "invoice_type",
            "invoice_title",
            "tax_number",
            "reason",
            "remark",
        ]
        widgets = {
            "order_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "订单ID"}
            ),
            "amount": forms.NumberInput(
                attrs={
                    "class": "layui-input",
                    "placeholder": "开票金额",
                    "step": "0.01",
                }
            ),
            "invoice_type": forms.Select(
                attrs={"class": "layui-input"}, choices=INVOICE_TYPE_CHOICES
            ),
            "invoice_title": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "开票抬头"}
            ),
            "tax_number": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "纳税人识别号"}
            ),
            "reason": forms.Textarea(attrs={"class": "layui-textarea", "rows": 4}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        order_query = Q(order_type="sales", delete_time=0)
        if self.instance and self.instance.order_id:
            order_query |= Q(id=self.instance.order_id)
        self.fields["order_id"].queryset = CustomerOrder.objects.filter(
            order_query
        ).select_related("customer").order_by("-order_date", "-id")
        self.fields["delivery_note"].queryset = DeliveryNote.objects.filter(
            status="delivered", customer_receipt_file__gt="",
            customer_receipt_date__isnull=False,
        ).filter(
            Q(sales_order__order_type="standard")
            | (Q(sales_order__contract__check_status=2)
               & Q(sales_order__contract__sign_time__gt=0)
               & ~Q(sales_order__contract__scan_file=""))
        ).select_related("customer", "sales_order").order_by("-create_time")
        self.fields["delivery_note"].label_from_instance = lambda note: (
            f"{note.code} / {note.customer.name} / ¥{note.total_amount}"
        )
        self.fields["order_id"].label_from_instance = lambda item: (
            f"{item.order_number} / {item.customer.name if item.customer_id else '未关联客户'} / ¥{item.amount}"
        )

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise ValidationError("开票金额必须大于0")
        return amount

    def clean_order_id(self):
        order = self.cleaned_data.get("order_id")
        return order.pk if order else 0

    def clean(self):
        cleaned_data = super().clean()
        order = CustomerOrder.objects.filter(pk=cleaned_data.get("order_id") or 0).first()
        note = cleaned_data.get("delivery_note")
        if order and note and order.customer_id != note.customer_id:
            self.add_error("delivery_note", "送货单客户与关联销售订单客户不一致")
        return cleaned_data


class OrderFinanceRecordForm(forms.ModelForm):
    """订单财务记录表单"""

    order_id = OptionalRelationChoiceField(
        queryset=CustomerOrder.objects.none(), required=True, empty_label="请选择订单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )

    class Meta:
        model = OrderFinanceRecord
        fields = [
            "order_id",
            "total_amount",
            "paid_amount",
            "payment_status",
            "due_date",
            "remark",
        ]
        widgets = {
            "order_id": forms.NumberInput(
                attrs={"class": "layui-input", "placeholder": "订单ID"}
            ),
            "total_amount": forms.NumberInput(
                attrs={
                    "class": "layui-input",
                    "placeholder": "订单金额",
                    "step": "0.01",
                }
            ),
            "paid_amount": forms.NumberInput(
                attrs={
                    "class": "layui-input",
                    "placeholder": "已付金额",
                    "step": "0.01",
                }
            ),
            "payment_status": forms.Select(attrs={"class": "layui-input"}),
            "due_date": forms.DateInput(attrs={"class": "layui-input", "type": "date"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }


    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        order_query = Q(delete_time=0)
        if self.instance and self.instance.order_id:
            order_query |= Q(id=self.instance.order_id)
        self.fields["order_id"].queryset = CustomerOrder.objects.filter(
            order_query
        ).select_related("customer").order_by("-order_date", "-id")
        self.fields["order_id"].label_from_instance = lambda item: (
            f"{item.order_number} / {item.customer.name if item.customer_id else '未关联客户'} / ¥{item.amount}"
        )

    def clean_order_id(self):
        order = self.cleaned_data.get("order_id")
        if not order:
            raise ValidationError("请选择关联订单")
        return order.id


class FinanceAccountForm(forms.ModelForm):
    """资金账户表单"""

    class Meta:
        model = FinanceAccount
        fields = [
            "name",
            "account_type",
            "bank_name",
            "account_no",
            "currency",
            "opening_balance",
            "current_balance",
            "status",
            "remark",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "layui-input"}),
            "account_type": forms.Select(attrs={"class": "layui-input"}),
            "bank_name": forms.TextInput(attrs={"class": "layui-input"}),
            "account_no": forms.TextInput(attrs={"class": "layui-input"}),
            "currency": forms.TextInput(attrs={"class": "layui-input"}),
            "opening_balance": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "current_balance": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean_currency(self):
        currency = (self.cleaned_data.get("currency") or "CNY").strip().upper()
        if len(currency) > 10:
            raise ValidationError("币种长度不能超过10位")
        return currency


class FinanceBudgetForm(forms.ModelForm):
    """预算管理表单"""

    class Meta:
        model = FinanceBudget
        fields = [
            "name",
            "department_id",
            "project_id",
            "period_type",
            "start_date",
            "end_date",
            "budget_amount",
            "used_amount",
            "warning_rate",
            "status",
            "remark",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "layui-input"}),
            "department_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "project_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "period_type": forms.Select(attrs={"class": "layui-input"}),
            "start_date": forms.DateInput(
                attrs={"class": "layui-input", "type": "date"}
            ),
            "end_date": forms.DateInput(attrs={"class": "layui-input", "type": "date"}),
            "budget_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "used_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "warning_rate": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        budget_amount = cleaned_data.get("budget_amount") or Decimal("0")
        used_amount = cleaned_data.get("used_amount") or Decimal("0")
        warning_rate = cleaned_data.get("warning_rate") or Decimal("0")
        if start_date and end_date and start_date > end_date:
            raise ValidationError("预算开始日期不能晚于结束日期")
        if budget_amount <= 0:
            raise ValidationError("预算金额必须大于0")
        if used_amount < 0:
            raise ValidationError("已用金额不能小于0")
        if used_amount > budget_amount:
            raise ValidationError("已用金额不能大于预算金额")
        if warning_rate < 0 or warning_rate > 100:
            raise ValidationError("预警比例必须在0到100之间")
        return cleaned_data


class AccountsReceivableForm(forms.ModelForm):
    """应收账款表单"""
    customer_id = OptionalRelationChoiceField(
        queryset=Customer.objects.none(),
        required=False,
        empty_label="请选择客户",
        label="客户",
        widget=forms.Select(
            attrs={"class": "layui-input", "lay-search": ""}
        ),
    )
    order_id = OptionalRelationChoiceField(
        queryset=CustomerOrder.objects.none(),
        required=False,
        empty_label="请选择销售订单",
        label="销售订单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    invoice_id = OptionalRelationChoiceField(
        queryset=Invoice.objects.none(),
        required=False,
        empty_label="请选择发票",
        label="发票",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )

    class Meta:
        model = AccountsReceivable
        fields = [
            "code",
            "customer_id",
            "order_id",
            "invoice_id",
            "amount",
            "received_amount",
            "due_date",
            "status",
            "remark",
        ]
        widgets = {
            "code": forms.TextInput(attrs={"class": "layui-input"}),
            "amount": forms.NumberInput(attrs={"class": "layui-input", "step": "0.01"}),
            "received_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "due_date": forms.DateInput(attrs={"class": "layui-input", "type": "date"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        customer_query = Q(delete_time=0)
        if self.instance and self.instance.customer_id:
            customer_query |= Q(id=self.instance.customer_id)
        self.fields["customer_id"].queryset = Customer.objects.filter(
            customer_query
        ).order_by("name", "id")
        self.fields["customer_id"].label_from_instance = lambda customer: customer.name
        selected_order_id = self.data.get("order_id") if self.is_bound else None
        order_query = Q(order_type="sales", delete_time=0)
        if selected_order_id or (self.instance and self.instance.order_id):
            order_query |= Q(id=selected_order_id or self.instance.order_id)
        self.fields["order_id"].queryset = CustomerOrder.objects.filter(
            order_query
        ).select_related("customer").order_by("-order_date", "-id")
        self.fields["order_id"].label_from_instance = lambda order: (
            f"{order.order_number} / {order.customer.name if order.customer_id else '未关联客户'} / ¥{order.amount}"
        )
        selected_invoice_id = self.data.get("invoice_id") if self.is_bound else None
        invoice_query = Q()
        if selected_invoice_id or (self.instance and self.instance.invoice_id):
            invoice_query |= Q(id=selected_invoice_id or self.instance.invoice_id)
        self.fields["invoice_id"].queryset = Invoice.objects.filter(
            invoice_query
        ).order_by("-create_time", "-id")
        self.fields["invoice_id"].label_from_instance = lambda invoice: (
            f"{invoice.code or '#' + str(invoice.id)} / {invoice.invoice_title or '未填写抬头'}"
        )
        sales_orders = list(self.fields["order_id"].queryset)
        invoices = list(self.fields["invoice_id"].queryset)
        self.fields["order_id"].widget.attrs["data-relation-meta"] = json.dumps(
            _relation_meta(sales_orders, customer_id="customer_id", amount="amount", due_date="order_date"),
            ensure_ascii=False,
        ).replace("<", "\\u003c")
        self.fields["invoice_id"].widget.attrs["data-relation-meta"] = json.dumps(
            _relation_meta(invoices, customer_id="customer_id", amount="amount", due_date="create_time"),
            ensure_ascii=False,
        ).replace("<", "\\u003c")
        for field_name in ("amount", "received_amount", "due_date"):
            self.fields[field_name].required = False

    def clean_customer_id(self):
        customer = self.cleaned_data.get("customer_id")
        return customer.id if customer else 0

    def clean_order_id(self):
        order = self.cleaned_data.get("order_id")
        return order.id if order else 0

    def clean_invoice_id(self):
        invoice = self.cleaned_data.get("invoice_id")
        return invoice.id if invoice else 0

    def clean(self):
        cleaned_data = super().clean()
        order = CustomerOrder.objects.filter(
            id=cleaned_data.get("order_id") or 0, delete_time=0
        ).first()
        invoice = Invoice.objects.filter(id=cleaned_data.get("invoice_id") or 0).first()
        customer_id = cleaned_data.get("customer_id") or 0
        if order and order.order_type != "sales":
            raise ValidationError("应收账款只能关联销售订单")
        if order:
            if customer_id and customer_id != order.customer_id:
                raise ValidationError("所选客户与销售订单客户不一致")
            customer_id = order.customer_id
            cleaned_data["customer_id"] = customer_id
            cleaned_data["amount"] = order.amount
            cleaned_data["due_date"] = _date_after(order.order_date)
        if invoice:
            invoice_order_id = InvoiceRequest.objects.filter(
                invoice_id=invoice.id
            ).values_list("order_id", flat=True).first() or 0
            if not order and invoice_order_id:
                order = CustomerOrder.objects.filter(
                    id=invoice_order_id, delete_time=0
                ).first()
                if order:
                    if order.order_type != "sales":
                        raise ValidationError("发票关联的订单不是销售订单")
                    cleaned_data["order_id"] = order.id
            elif order and invoice_order_id and order.id != invoice_order_id:
                raise ValidationError("所选发票与销售订单不一致")
            if invoice.customer_id and customer_id and invoice.customer_id != customer_id:
                raise ValidationError("所选客户与发票客户不一致")
            if not customer_id:
                customer_id = invoice.customer_id
                cleaned_data["customer_id"] = customer_id
            if not order:
                cleaned_data["amount"] = invoice.amount
                cleaned_data["due_date"] = _timestamp_date(invoice.create_time)
        if not customer_id:
            raise ValidationError("请选择客户或关联销售订单/发票")
        if order and AccountsReceivable.objects.filter(
            order_id=order.id
        ).exclude(pk=self.instance.pk if self.instance.pk else 0).exists():
            raise ValidationError("该销售订单已经存在应收账款")
        if invoice and AccountsReceivable.objects.filter(
            invoice_id=invoice.id
        ).exclude(pk=self.instance.pk if self.instance.pk else 0).exists():
            raise ValidationError("该发票已经存在应收账款")
        amount = cleaned_data.get("amount") or Decimal("0")
        linked_receipts = None
        if order:
            linked_receipts = Income.objects.filter(order_id=order.id).aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0")
        if invoice:
            invoice_receipts = Income.objects.filter(invoice_id=invoice.id).aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0")
            verified_receipts = InvoiceVerifyRecord.objects.filter(
                invoice_id=invoice.id
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0")
            invoice_receipts += verified_receipts
            linked_receipts = max(linked_receipts or Decimal("0"), invoice_receipts)
        if linked_receipts is not None:
            cleaned_data["received_amount"] = min(linked_receipts, amount)
            cleaned_data["status"] = (
                "settled" if linked_receipts >= amount
                else "partial" if linked_receipts > 0 else "pending"
            )
        received_amount = cleaned_data.get("received_amount") or Decimal("0")
        if amount <= 0:
            raise ValidationError("应收金额必须大于0")
        if received_amount < 0:
            raise ValidationError("已收金额不能小于0")
        if received_amount > amount:
            raise ValidationError("已收金额不能大于应收金额")
        return cleaned_data


class AccountsPayableForm(forms.ModelForm):
    """应付账款表单"""
    supplier_id = OptionalRelationChoiceField(
        queryset=Supplier.objects.none(),
        required=False,
        empty_label="请选择供应商",
        label="供应商",
        widget=forms.Select(
            attrs={"class": "layui-input", "lay-search": ""}
        ),
    )
    order_id = OptionalRelationChoiceField(
        queryset=CustomerOrder.objects.none(),
        required=False,
        empty_label="请选择采购订单",
        label="采购订单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    purchase_order_id = OptionalRelationChoiceField(
        queryset=PurchaseOrder.objects.none(),
        required=False,
        empty_label="请选择库存采购单",
        label="库存采购单",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    purchase_contract_id = OptionalRelationChoiceField(
        queryset=Purchase.objects.none(),
        required=False,
        empty_label="请选择采购合同",
        label="采购合同",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )
    expense_id = OptionalRelationChoiceField(
        queryset=Expense.objects.none(),
        required=False,
        empty_label="请选择报销记录",
        label="报销记录",
        widget=forms.Select(attrs={"class": "layui-input", "lay-search": ""}),
    )

    class Meta:
        model = AccountsPayable
        fields = [
            "code",
            "supplier_id",
            "order_id",
            "purchase_order_id",
            "purchase_contract_id",
            "expense_id",
            "amount",
            "paid_amount",
            "due_date",
            "status",
            "remark",
        ]
        widgets = {
            "code": forms.TextInput(attrs={"class": "layui-input"}),
            "expense_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "amount": forms.NumberInput(attrs={"class": "layui-input", "step": "0.01"}),
            "paid_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "due_date": forms.DateInput(attrs={"class": "layui-input", "type": "date"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        supplier_query = Q(is_active=True)
        if self.instance and self.instance.supplier_id:
            supplier_query |= Q(id=self.instance.supplier_id)
        self.fields["supplier_id"].queryset = Supplier.objects.filter(
            supplier_query
        ).order_by("name", "id")
        self.fields["supplier_id"].label_from_instance = lambda supplier: supplier.name
        selected_order_id = self.data.get("order_id") if self.is_bound else None
        order_query = Q(order_type="purchase", delete_time=0)
        if selected_order_id or (self.instance and self.instance.order_id):
            order_query |= Q(id=selected_order_id or self.instance.order_id)
        self.fields["order_id"].queryset = CustomerOrder.objects.filter(
            order_query
        ).select_related("supplier").order_by("-order_date", "-id")
        self.fields["order_id"].label_from_instance = lambda order: (
            f"{order.order_number} / {order.supplier.name if order.supplier_id else '未关联供应商'} / ¥{order.amount}"
        )
        selected_purchase_order_id = self.data.get("purchase_order_id") if self.is_bound else None
        purchase_order_query = Q(status__in=[1, 2, 3, 4])
        if selected_purchase_order_id or (self.instance and self.instance.purchase_order_id):
            purchase_order_query |= Q(
                id=selected_purchase_order_id or self.instance.purchase_order_id
            )
        self.fields["purchase_order_id"].queryset = PurchaseOrder.objects.filter(
            purchase_order_query
        ).select_related("supplier").order_by("-order_date", "-id")
        self.fields["purchase_order_id"].label_from_instance = lambda purchase_order: (
            f"{purchase_order.code} / {purchase_order.supplier.name} / ¥{purchase_order.total_amount}"
        )
        selected_purchase_contract_id = self.data.get("purchase_contract_id") if self.is_bound else None
        purchase_contract_query = Q(delete_time__isnull=True)
        if selected_purchase_contract_id or (self.instance and self.instance.purchase_contract_id):
            purchase_contract_query |= Q(
                id=selected_purchase_contract_id or self.instance.purchase_contract_id
            )
        self.fields["purchase_contract_id"].queryset = Purchase.objects.filter(
            purchase_contract_query
        ).order_by("-sign_time", "-id")
        self.fields["purchase_contract_id"].label_from_instance = lambda contract: (
            f"{contract.code or contract.name} / ¥{contract.amount}"
        )
        selected_expense_id = self.data.get("expense_id") if self.is_bound else None
        expense_query = Q()
        if selected_expense_id or (self.instance and self.instance.expense_id):
            expense_query |= Q(id=selected_expense_id or self.instance.expense_id)
        self.fields["expense_id"].queryset = Expense.objects.filter(
            expense_query
        ).order_by("-create_time", "-id")
        self.fields["expense_id"].label_from_instance = lambda expense: (
            f"{expense.code or '#' + str(expense.id)} / ¥{expense.cost}"
        )
        purchase_orders = list(self.fields["order_id"].queryset)
        inventory_purchase_orders = list(self.fields["purchase_order_id"].queryset)
        purchase_contracts = list(self.fields["purchase_contract_id"].queryset)
        expenses = list(self.fields["expense_id"].queryset)
        self.fields["order_id"].widget.attrs["data-relation-meta"] = json.dumps(
            _relation_meta(
                purchase_orders,
                supplier_id="supplier_id",
                amount="amount",
                due_date="order_date",
            ),
            ensure_ascii=False,
        ).replace("<", "\\u003c")
        self.fields["expense_id"].widget.attrs["data-relation-meta"] = json.dumps(
            _relation_meta(
                expenses,
                amount="cost",
                due_date="expense_time",
            ),
            ensure_ascii=False,
        ).replace("<", "\\u003c")
        self.fields["purchase_order_id"].widget.attrs["data-relation-meta"] = json.dumps(
            _relation_meta(
                inventory_purchase_orders,
                supplier_id="supplier_id",
                amount="total_amount",
                due_date="order_date",
            ),
            ensure_ascii=False,
        ).replace("<", "\\u003c")
        self.fields["purchase_contract_id"].widget.attrs["data-relation-meta"] = json.dumps(
            _relation_meta(
                purchase_contracts,
                amount="amount",
                due_date="sign_time",
            ),
            ensure_ascii=False,
        ).replace("<", "\\u003c")
        for field_name in ("amount", "due_date", "paid_amount"):
            self.fields[field_name].required = False

    def clean_supplier_id(self):
        supplier = self.cleaned_data.get("supplier_id")
        return supplier.id if supplier else 0

    def clean_order_id(self):
        order = self.cleaned_data.get("order_id")
        return order.id if order else 0

    def clean_purchase_order_id(self):
        purchase_order = self.cleaned_data.get("purchase_order_id")
        return purchase_order.id if purchase_order else 0

    def clean_purchase_contract_id(self):
        contract = self.cleaned_data.get("purchase_contract_id")
        return contract.id if contract else 0

    def clean_expense_id(self):
        expense = self.cleaned_data.get("expense_id")
        return expense.id if expense else 0

    def clean(self):
        cleaned_data = super().clean()
        order = CustomerOrder.objects.filter(
            id=cleaned_data.get("order_id") or 0, delete_time=0
        ).first()
        purchase_order = PurchaseOrder.objects.filter(
            id=cleaned_data.get("purchase_order_id") or 0
        ).select_related("supplier").first()
        purchase_contract = Purchase.objects.filter(
            id=cleaned_data.get("purchase_contract_id") or 0
        ).first()
        expense = Expense.objects.filter(id=cleaned_data.get("expense_id") or 0).first()
        supplier_id = cleaned_data.get("supplier_id") or 0
        if order and order.order_type != "purchase":
            raise ValidationError("应付账款只能关联采购订单")
        if sum(bool(value) for value in (order, purchase_order, purchase_contract, expense)) > 1:
            raise ValidationError("库存采购单、采购订单、采购合同和报销记录只能选择一个")
        if order:
            if supplier_id and supplier_id != order.supplier_id:
                raise ValidationError("所选供应商与采购订单供应商不一致")
            if not order.supplier_id:
                raise ValidationError("采购订单未关联供应商")
            cleaned_data["supplier_id"] = order.supplier_id
            cleaned_data["amount"] = order.amount
            cleaned_data["due_date"] = _date_after(order.order_date)
        if purchase_order:
            if purchase_order.status in (5, 6):
                raise ValidationError("库存采购单已取消或中止，不能登记应付")
            if supplier_id and supplier_id != purchase_order.supplier_id:
                raise ValidationError("所选供应商与库存采购单供应商不一致")
            if not purchase_order.supplier_id:
                raise ValidationError("库存采购单未关联供应商")
            cleaned_data["supplier_id"] = purchase_order.supplier_id
            cleaned_data["amount"] = purchase_order.total_amount
            cleaned_data["due_date"] = _date_after(purchase_order.order_date)
        if purchase_contract:
            cleaned_data["amount"] = purchase_contract.amount
            cleaned_data["due_date"] = _date_after(purchase_contract.sign_time)
        if expense:
            cleaned_data["amount"] = expense.cost
            cleaned_data["due_date"] = _timestamp_date(expense.expense_time)
        if not supplier_id and not order and not purchase_order and not purchase_contract and not expense:
            raise ValidationError("请选择供应商或关联采购订单/库存采购单/采购合同/报销记录")
        if order and AccountsPayable.objects.filter(
            order_id=order.id
        ).exclude(pk=self.instance.pk if self.instance.pk else 0).exists():
            raise ValidationError("该采购订单已经存在应付账款")
        if purchase_order and AccountsPayable.objects.filter(
            purchase_order_id=purchase_order.id
        ).exclude(pk=self.instance.pk if self.instance.pk else 0).exists():
            raise ValidationError("该库存采购单已经存在应付账款")
        if purchase_contract and AccountsPayable.objects.filter(
            purchase_contract_id=purchase_contract.id
        ).exclude(pk=self.instance.pk if self.instance.pk else 0).exists():
            raise ValidationError("该采购合同已经存在应付账款")
        if expense and AccountsPayable.objects.filter(
            expense_id=expense.id
        ).exclude(pk=self.instance.pk if self.instance.pk else 0).exists():
            raise ValidationError("该报销记录已经存在应付账款")
        amount = cleaned_data.get("amount") or Decimal("0")
        linked_payments = None
        if order:
            linked_payments = Payment.objects.filter(order_id=order.id)
        elif purchase_order:
            linked_payments = Payment.objects.filter(purchase_order_id=purchase_order.id)
        elif purchase_contract:
            linked_payments = Payment.objects.filter(
                purchase_contract_id=purchase_contract.id
            )
        elif expense:
            linked_payments = Payment.objects.filter(expense_id=expense.id)
        if linked_payments is not None:
            paid_amount = linked_payments.aggregate(total=Sum("amount"))["total"] or Decimal("0")
            cleaned_data["paid_amount"] = paid_amount
            cleaned_data["status"] = (
                "settled" if paid_amount >= amount
                else "partial" if paid_amount > 0 else "pending"
            )
        paid_amount = cleaned_data.get("paid_amount") or Decimal("0")
        if amount <= 0:
            raise ValidationError("应付金额必须大于0")
        if paid_amount < 0:
            raise ValidationError("已付金额不能小于0")
        if paid_amount > amount:
            raise ValidationError("已付金额不能大于应付金额")
        return cleaned_data


class BankTransactionForm(forms.ModelForm):
    """银行流水表单"""

    class Meta:
        model = BankTransaction
        fields = [
            "account",
            "transaction_date",
            "direction",
            "amount",
            "counterparty",
            "transaction_no",
            "purpose",
            "match_status",
            "related_type",
            "related_id",
            "remark",
        ]
        widgets = {
            "account": forms.Select(attrs={"class": "layui-input"}),
            "transaction_date": forms.DateTimeInput(
                attrs={"class": "layui-input", "type": "datetime-local"}
            ),
            "direction": forms.Select(attrs={"class": "layui-input"}),
            "amount": forms.NumberInput(attrs={"class": "layui-input", "step": "0.01"}),
            "counterparty": forms.TextInput(attrs={"class": "layui-input"}),
            "transaction_no": forms.TextInput(attrs={"class": "layui-input"}),
            "purpose": forms.TextInput(attrs={"class": "layui-input"}),
            "match_status": forms.Select(attrs={"class": "layui-input"}),
            "related_type": forms.TextInput(attrs={"class": "layui-input"}),
            "related_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean_amount(self):
        amount = self.cleaned_data.get("amount") or Decimal("0")
        if amount <= 0:
            raise ValidationError("流水金额必须大于0")
        return amount


class BankReconciliationForm(forms.ModelForm):
    """银行对账表单"""

    class Meta:
        model = BankReconciliation
        fields = [
            "account",
            "period",
            "book_balance",
            "bank_balance",
            "status",
            "remark",
        ]
        widgets = {
            "account": forms.Select(attrs={"class": "layui-input"}),
            "period": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "例如 2026-06"}
            ),
            "book_balance": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "bank_balance": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }


class LedgerVoucherForm(forms.ModelForm):
    """总账凭证表单"""

    class Meta:
        model = LedgerVoucher
        fields = [
            "voucher_no",
            "voucher_date",
            "summary",
            "debit_amount",
            "credit_amount",
            "source_type",
            "source_id",
            "status",
            "remark",
        ]
        widgets = {
            "voucher_no": forms.TextInput(attrs={"class": "layui-input"}),
            "voucher_date": forms.DateInput(
                attrs={"class": "layui-input", "type": "date"}
            ),
            "summary": forms.TextInput(attrs={"class": "layui-input"}),
            "debit_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "credit_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "source_type": forms.TextInput(attrs={"class": "layui-input"}),
            "source_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean(self):
        cleaned_data = super().clean()
        debit = cleaned_data.get("debit_amount") or Decimal("0")
        credit = cleaned_data.get("credit_amount") or Decimal("0")
        if debit != credit:
            raise ValidationError("凭证借贷金额必须相等")
        return cleaned_data


class TaxRecordForm(forms.ModelForm):
    """税务管理表单"""

    class Meta:
        model = TaxRecord
        fields = [
            "period",
            "tax_type",
            "taxable_amount",
            "tax_rate",
            "tax_amount",
            "declared_date",
            "paid_date",
            "due_date",
            "status",
            "remark",
        ]
        widgets = {
            "period": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "例如 2026-06"}
            ),
            "tax_type": forms.Select(attrs={"class": "layui-input"}),
            "taxable_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "tax_rate": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "tax_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "declared_date": forms.DateInput(
                attrs={"class": "layui-input", "type": "date"}
            ),
            "paid_date": forms.DateInput(
                attrs={"class": "layui-input", "type": "date"}
            ),
            "due_date": forms.DateInput(attrs={"class": "layui-input", "type": "date"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean(self):
        cleaned_data = super().clean()
        taxable_amount = cleaned_data.get("taxable_amount") or Decimal("0")
        tax_rate = cleaned_data.get("tax_rate") or Decimal("0")
        tax_amount = cleaned_data.get("tax_amount") or Decimal("0")
        if taxable_amount < 0:
            raise ValidationError("计税金额不能小于0")
        if tax_rate < 0 or tax_rate > 100:
            raise ValidationError("税率必须在0到100之间")
        if tax_amount < 0:
            raise ValidationError("税额不能小于0")
        return cleaned_data


class FixedAssetForm(forms.ModelForm):
    """固定资产财务档案表单"""

    class Meta:
        model = FixedAsset
        fields = [
            "asset",
            "salvage_value",
            "depreciation_months",
            "accumulated_depreciation",
            "status",
            "remark",
        ]
        widgets = {
            "asset": forms.Select(attrs={"class": "layui-input"}),
            "salvage_value": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "depreciation_months": forms.NumberInput(attrs={"class": "layui-input"}),
            "accumulated_depreciation": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean(self):
        cleaned_data = super().clean()
        asset = cleaned_data.get("asset")
        original_value = asset.purchase_price if asset else Decimal("0")
        salvage_value = cleaned_data.get("salvage_value") or Decimal("0")
        accumulated = cleaned_data.get("accumulated_depreciation") or Decimal("0")
        months = cleaned_data.get("depreciation_months") or 0
        if not asset:
            raise ValidationError("请选择行政固定资产")
        if FixedAsset.objects.filter(asset=asset).exclude(pk=self.instance.pk).exists():
            raise ValidationError("该行政固定资产已存在财务档案")
        if original_value <= 0:
            raise ValidationError("行政资产购买价格必须大于0")
        if salvage_value < 0 or salvage_value > original_value:
            raise ValidationError("残值不能小于0且不能大于资产原值")
        if accumulated < 0 or accumulated > original_value:
            raise ValidationError("累计折旧不能小于0且不能大于资产原值")
        if months <= 0:
            raise ValidationError("折旧月数必须大于0")
        return cleaned_data


class CostAllocationForm(forms.ModelForm):
    """成本分摊表单"""

    class Meta:
        model = CostAllocation
        fields = [
            "allocation_no",
            "period",
            "source_type",
            "source_id",
            "total_amount",
            "department_id",
            "project_id",
            "allocation_basis",
            "status",
            "remark",
        ]
        widgets = {
            "allocation_no": forms.TextInput(attrs={"class": "layui-input"}),
            "period": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "例如 2026-06"}
            ),
            "source_type": forms.TextInput(attrs={"class": "layui-input"}),
            "source_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "total_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "department_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "project_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "allocation_basis": forms.TextInput(attrs={"class": "layui-input"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean_total_amount(self):
        amount = self.cleaned_data.get("total_amount") or Decimal("0")
        if amount <= 0:
            raise ValidationError("分摊总额必须大于0")
        return amount


class FinancialPeriodCloseForm(forms.ModelForm):
    """期间结账表单"""

    class Meta:
        model = FinancialPeriodClose
        fields = [
            "period",
            "income_amount",
            "expense_amount",
            "profit_amount",
            "status",
            "remark",
        ]
        widgets = {
            "period": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "例如 2026-06"}
            ),
            "income_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "expense_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "profit_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }


class FinancialReportForm(forms.ModelForm):
    """财务报表表单"""

    class Meta:
        model = FinancialReport
        fields = [
            "report_no",
            "report_type",
            "period",
            "total_assets",
            "total_liabilities",
            "total_equity",
            "revenue_amount",
            "cost_amount",
            "profit_amount",
            "status",
            "remark",
        ]
        widgets = {
            "report_no": forms.TextInput(attrs={"class": "layui-input"}),
            "report_type": forms.Select(attrs={"class": "layui-input"}),
            "period": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "例如 2026-06"}
            ),
            "total_assets": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "total_liabilities": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "total_equity": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "revenue_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "cost_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "profit_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }


class ChartOfAccountForm(forms.ModelForm):
    """会计科目表单"""

    class Meta:
        model = ChartOfAccount
        fields = [
            "code",
            "name",
            "account_type",
            "parent",
            "level",
            "is_leaf",
            "balance_direction",
            "status",
            "remark",
        ]
        widgets = {
            "code": forms.TextInput(attrs={"class": "layui-input"}),
            "name": forms.TextInput(attrs={"class": "layui-input"}),
            "account_type": forms.Select(attrs={"class": "layui-input"}),
            "parent": forms.Select(attrs={"class": "layui-input"}),
            "level": forms.NumberInput(attrs={"class": "layui-input"}),
            "is_leaf": forms.CheckboxInput(attrs={"lay-skin": "switch"}),
            "balance_direction": forms.Select(attrs={"class": "layui-input"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean(self):
        cleaned_data = super().clean()
        parent = cleaned_data.get("parent")
        level = cleaned_data.get("level") or 1
        if parent and self.instance.pk == parent.pk:
            raise ValidationError("上级科目不能选择自身")
        if level <= 0:
            raise ValidationError("科目级次必须大于0")
        return cleaned_data


class LedgerVoucherLineForm(forms.ModelForm):
    """凭证明细表单"""

    class Meta:
        model = LedgerVoucherLine
        fields = [
            "voucher",
            "account",
            "summary",
            "debit_amount",
            "credit_amount",
            "auxiliary_type",
            "auxiliary_id",
            "remark",
        ]
        widgets = {
            "voucher": forms.Select(attrs={"class": "layui-input"}),
            "account": forms.Select(attrs={"class": "layui-input"}),
            "summary": forms.TextInput(attrs={"class": "layui-input"}),
            "debit_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "credit_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "auxiliary_type": forms.TextInput(attrs={"class": "layui-input"}),
            "auxiliary_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean(self):
        cleaned_data = super().clean()
        debit = cleaned_data.get("debit_amount") or Decimal("0")
        credit = cleaned_data.get("credit_amount") or Decimal("0")
        if debit < 0 or credit < 0:
            raise ValidationError("借贷金额不能小于0")
        if debit == 0 and credit == 0:
            raise ValidationError("借方金额和贷方金额不能同时为0")
        if debit > 0 and credit > 0:
            raise ValidationError("同一明细不能同时填写借方和贷方金额")
        return cleaned_data


class CashFlowPlanForm(forms.ModelForm):
    """现金流计划表单"""

    class Meta:
        model = CashFlowPlan
        fields = [
            "plan_no",
            "flow_type",
            "category",
            "expected_date",
            "expected_amount",
            "actual_amount",
            "account",
            "source_type",
            "source_id",
            "status",
            "remark",
        ]
        widgets = {
            "plan_no": forms.TextInput(attrs={"class": "layui-input"}),
            "flow_type": forms.Select(attrs={"class": "layui-input"}),
            "category": forms.TextInput(attrs={"class": "layui-input"}),
            "expected_date": forms.DateInput(
                attrs={"class": "layui-input", "type": "date"}
            ),
            "expected_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "actual_amount": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.01"}
            ),
            "account": forms.Select(attrs={"class": "layui-input"}),
            "source_type": forms.TextInput(attrs={"class": "layui-input"}),
            "source_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean(self):
        cleaned_data = super().clean()
        expected_amount = cleaned_data.get("expected_amount") or Decimal("0")
        actual_amount = cleaned_data.get("actual_amount") or Decimal("0")
        if expected_amount <= 0:
            raise ValidationError("预计金额必须大于0")
        if actual_amount < 0:
            raise ValidationError("实际金额不能小于0")
        return cleaned_data


class FinancialRatioForm(forms.ModelForm):
    """财务指标表单"""

    class Meta:
        model = FinancialRatio
        fields = [
            "period",
            "ratio_type",
            "name",
            "value",
            "target_value",
            "warning_value",
            "unit",
            "status",
            "remark",
        ]
        widgets = {
            "period": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "例如 2026-06"}
            ),
            "ratio_type": forms.Select(attrs={"class": "layui-input"}),
            "name": forms.TextInput(attrs={"class": "layui-input"}),
            "value": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.0001"}
            ),
            "target_value": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.0001"}
            ),
            "warning_value": forms.NumberInput(
                attrs={"class": "layui-input", "step": "0.0001"}
            ),
            "unit": forms.TextInput(attrs={"class": "layui-input"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }


class ExpenseAccrualForm(forms.ModelForm):
    """费用计提表单"""

    class Meta:
        model = ExpenseAccrual
        fields = [
            "accrual_no",
            "period",
            "expense_type",
            "amount",
            "department_id",
            "project_id",
            "voucher",
            "status",
            "remark",
        ]
        widgets = {
            "accrual_no": forms.TextInput(attrs={"class": "layui-input"}),
            "period": forms.TextInput(
                attrs={"class": "layui-input", "placeholder": "例如 2026-06"}
            ),
            "expense_type": forms.TextInput(attrs={"class": "layui-input"}),
            "amount": forms.NumberInput(attrs={"class": "layui-input", "step": "0.01"}),
            "department_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "project_id": forms.NumberInput(attrs={"class": "layui-input"}),
            "voucher": forms.Select(attrs={"class": "layui-input"}),
            "status": forms.Select(attrs={"class": "layui-input"}),
            "remark": forms.Textarea(attrs={"class": "layui-textarea", "rows": 2}),
        }

    def clean_amount(self):
        amount = self.cleaned_data.get("amount") or Decimal("0")
        if amount <= 0:
            raise ValidationError("计提金额必须大于0")
        return amount


class ExpenseSubmitForm(forms.Form):
    """报销提交表单"""

    expense_id = forms.IntegerField(widget=forms.HiddenInput())


class ExpenseApproveForm(forms.Form):
    """报销审批表单"""

    expense_id = forms.IntegerField(widget=forms.HiddenInput())
    action = forms.ChoiceField(choices=[("approved", "通过"), ("rejected", "驳回")])
    approved_amount = forms.DecimalField(
        required=False,
        min_value=Decimal("0"),
        widget=forms.NumberInput(attrs={"step": "0.01"}),
    )
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))


class ExpensePaymentForm(forms.Form):
    """报销付款表单"""

    expense_id = forms.IntegerField(widget=forms.HiddenInput())
    amount = forms.DecimalField(
        min_value=Decimal("0.01"), widget=forms.NumberInput(attrs={"step": "0.01"})
    )
    remark = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))


class InvoiceIssueForm(forms.Form):
    """发票开具表单"""

    invoice_id = forms.IntegerField(widget=forms.HiddenInput())


class IncomeVerifyForm(forms.Form):
    """回款核销表单"""

    income_id = forms.IntegerField(widget=forms.HiddenInput())
    verify_data = forms.JSONField(widget=forms.HiddenInput())


class BatchApprovalForm(forms.Form):
    """批量审批表单"""

    expense_ids = forms.JSONField(widget=forms.HiddenInput())
    action = forms.ChoiceField(choices=[("approve", "通过"), ("reject", "驳回")])
