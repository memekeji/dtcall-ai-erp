"""
财务管理模块视图
只使用有数据库表的模型
"""

import csv
import io
import json
import logging
import os
import re
import time
from datetime import date
from decimal import Decimal

from django.shortcuts import render, get_object_or_404
from django.views.generic import CreateView, UpdateView
from django.views import View
from django.http import JsonResponse, HttpResponseRedirect, Http404
from django.urls import reverse_lazy
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..forms import (
    AccountsPayableForm,
    AccountsReceivableForm,
    BankReconciliationForm,
    BankTransactionForm,
    CostAllocationForm,
    FinanceAccountForm,
    FinanceBudgetForm,
    FinancialPeriodCloseForm,
    FinancialReportForm,
    ChartOfAccountForm,
    LedgerVoucherLineForm,
    CashFlowPlanForm,
    FinancialRatioForm,
    ExpenseAccrualForm,
    ExpenseForm,
    FixedAssetForm,
    IncomeForm,
    InvoiceForm,
    InvoiceRequestForm,
    LedgerVoucherForm,
    PaymentForm,
    TaxRecordForm,
)
from ..models import (
    AccountsPayable,
    AccountsReceivable,
    BankReconciliation,
    BankTransaction,
    CostAllocation,
    Expense,
    FinanceAccount,
    FinanceBudget,
    FinanceStatus,
    FinancialPeriodClose,
    FinancialReport,
    ChartOfAccount,
    LedgerVoucherLine,
    CashFlowPlan,
    FinancialRatio,
    ExpenseAccrual,
    FixedAsset,
    Income,
    Invoice,
    InvoiceRequest,
    InvoiceVerifyRecord,
    LedgerVoucher,
    OrderFinanceRecord,
    Payment,
    FinanceStatusMapping,
    TaxRecord,
)
from ..services import (
    AdvancedFinanceService,
    BankTransactionService,
    ExpenseService,
    FinanceLinkageService,
    FinanceStatisticsService,
    IncomeService,
    InvoiceService,
    InvoiceRequestService,
    PaymentService,
)
from ..access import finance_scope, scope_finance_form
from apps.common.utils import timestamp_to_date, safe_int, build_error_response
from apps.common.constants import ApiResponseCode, CommonConstant
from apps.contract.models import Supplier
from apps.customer.models import Customer, CustomerContract, CustomerOrder
from apps.user.models import Admin, SystemConfiguration

logger = logging.getLogger('apps.finance.views')


FINANCE_BANK_IMPORT_ALIAS_CONFIG_KEY = "finance_bank_import_field_aliases"


DEFAULT_IMPORT_FIELD_ALIASES = {
    "transaction_no": {
        "transactionno",
        "transaction_no",
        "流水号",
        "交易流水号",
        "银行流水号",
        "凭证号",
    },
    "transaction_date": {
        "transactiondate",
        "transaction_date",
        "交易时间",
        "交易日期",
        "记账时间",
        "入账时间",
        "流水时间",
    },
    "direction": {
        "direction",
        "收支方向",
        "借贷方向",
        "交易方向",
        "收入支出",
        "收支",
    },
    "amount": {
        "amount",
        "交易金额",
        "发生额",
        "金额",
        "收支金额",
    },
    "counterparty": {
        "counterparty",
        "交易对方",
        "对方户名",
        "对方名称",
        "对手方",
        "往来单位",
    },
    "customer_name": {"customername", "customer_name", "客户名称", "客户", "回款客户"},
    "supplier_name": {"suppliername", "supplier_name", "供应商名称", "供应商", "付款供应商"},
    "order_number": {"ordernumber", "order_number", "订单号", "客户订单", "销售订单号"},
    "contract_number": {"contractnumber", "contract_number", "合同号", "合同编号"},
    "invoice_code": {"invoicecode", "invoice_code", "发票号", "发票编号", "发票代码"},
    "purpose": {"purpose", "用途", "摘要", "备注", "交易摘要", "业务摘要"},
}


def normalize_import_header(value):
    return re.sub(r"[\s_\-()/\\（）]+", "", str(value or "").strip().lower())


def clean_import_value(value):
    if value is None:
        return ""
    if hasattr(value, "to_pydatetime"):
        value = value.to_pydatetime()
    if isinstance(value, float):
        if value != value:
            return ""
        if value.is_integer():
            return str(int(value))
        return str(value)
    return str(value).strip()


def parse_bool_flag(value):
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def normalize_alias_config(raw_aliases):
    if not isinstance(raw_aliases, dict):
        raise ValueError("字段模板必须是JSON对象")

    normalized = {}
    for field in DEFAULT_IMPORT_FIELD_ALIASES:
        values = raw_aliases.get(field)
        if values is None:
            continue
        if not isinstance(values, list):
            raise ValueError(f"{field} 的别名必须是数组")
        aliases = []
        for value in values:
            text = normalize_import_header(value)
            if text and text not in aliases:
                aliases.append(text)
        normalized[field] = aliases
    return normalized


def get_bank_import_field_aliases():
    aliases = {
        field: [normalize_import_header(value) for value in sorted(values)]
        for field, values in DEFAULT_IMPORT_FIELD_ALIASES.items()
    }
    config = SystemConfiguration.objects.filter(
        key=FINANCE_BANK_IMPORT_ALIAS_CONFIG_KEY, is_active=True
    ).first()
    if not config or not config.value:
        return aliases
    try:
        custom_aliases = normalize_alias_config(json.loads(config.value))
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning("银行导入字段模板配置无效: %s", exc)
        return aliases

    for field, values in custom_aliases.items():
        merged = []
        for value in values + aliases.get(field, []):
            if value and value not in merged:
                merged.append(value)
        aliases[field] = merged
    return aliases


def save_bank_import_field_aliases(raw_aliases):
    aliases = normalize_alias_config(raw_aliases)
    config, _ = SystemConfiguration.objects.get_or_create(
        key=FINANCE_BANK_IMPORT_ALIAS_CONFIG_KEY,
        defaults={"description": "财务银行导入字段别名模板", "is_active": True, "value": "{}"},
    )
    config.value = json.dumps(aliases, ensure_ascii=False)
    config.description = "财务银行导入字段别名模板"
    config.is_active = True
    config.save(update_fields=["value", "description", "is_active", "updated_at"])
    return aliases


def read_uploaded_table(uploaded_file):
    extension = os.path.splitext(uploaded_file.name or "")[1].lower()
    if extension == ".csv":
        raw_bytes = uploaded_file.read()
        uploaded_file.seek(0)
        last_error = None
        for encoding in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
            try:
                text = raw_bytes.decode(encoding)
                rows = list(csv.DictReader(io.StringIO(text)))
                return rows
            except UnicodeDecodeError as exc:
                last_error = exc
        raise ValueError(f"CSV文件编码无法识别: {last_error}")

    if extension in {".xlsx", ".xls"}:
        import pandas as pd

        dataframe = pd.read_excel(uploaded_file, dtype=object).fillna("")
        uploaded_file.seek(0)
        return dataframe.to_dict(orient="records")

    raise ValueError("仅支持 .csv、.xlsx、.xls 文件")


def map_uploaded_bank_rows(rows, field_aliases=None):
    aliases_map = field_aliases or get_bank_import_field_aliases()
    mapped_rows = []
    for row in rows:
        normalized_row = {field: "" for field in aliases_map}
        for raw_key, raw_value in (row or {}).items():
            normalized_key = normalize_import_header(raw_key)
            if not normalized_key:
                continue
            for target_field, aliases in aliases_map.items():
                if normalized_key in aliases:
                    normalized_row[target_field] = clean_import_value(raw_value)
                    break
        if any(value for value in normalized_row.values()):
            mapped_rows.append(normalized_row)
    return mapped_rows


def get_bank_accounts():
    accounts = FinanceAccount.objects.filter(account_type="bank").order_by("-id")
    if accounts.exists():
        return accounts
    return FinanceAccount.objects.order_by("-id")


def serialize_invoice_request(invoice_request):
    order = (
        CustomerOrder.objects.select_related("customer", "invoice_request_user")
        .filter(id=invoice_request.order_id)
        .first()
    )
    applicant = Admin.objects.filter(id=invoice_request.applicant_id).first()
    reviewer = Admin.objects.filter(id=invoice_request.reviewer_id).first()
    create_time = (
        timestamp_to_date(invoice_request.create_time)
        if invoice_request.create_time
        else ""
    )
    review_time = (
        timestamp_to_date(invoice_request.review_time)
        if invoice_request.review_time
        else ""
    )
    return {
        "id": invoice_request.id,
        "order_id": invoice_request.order_id,
        "order_number": order.order_number if order else "",
        "customer_name": (
            order.customer.name if order and getattr(order, "customer_id", 0) else ""
        ),
        "amount": float(invoice_request.amount),
        "invoice_type": invoice_request.invoice_type,
        "invoice_type_display": FinanceStatusMapping.INVOICE_TYPE_MAP.get(
            invoice_request.invoice_type, str(invoice_request.invoice_type)
        ),
        "invoice_title": invoice_request.invoice_title,
        "tax_number": invoice_request.tax_number,
        "reason": invoice_request.reason,
        "status": invoice_request.status,
        "status_display": invoice_request.get_status_display(),
        "applicant_id": invoice_request.applicant_id,
        "applicant": applicant.name if applicant else "",
        "reviewer_id": invoice_request.reviewer_id,
        "reviewer": reviewer.name if reviewer else "",
        "review_comment": invoice_request.review_comment,
        "invoice_id": invoice_request.invoice_id,
        "create_time": create_time,
        "review_time": review_time,
    }


def serialize_invoice(invoice):
    from apps.project.models import Project

    customer = Customer.objects.filter(id=invoice.customer_id).first()
    contract = CustomerContract.objects.filter(id=invoice.contract_id).first()
    project = Project.objects.filter(id=invoice.project_id).first()
    remaining_amount = invoice.amount - invoice.enter_amount
    return {
        "id": invoice.id,
        "code": invoice.code,
        "customer_id": invoice.customer_id,
        "customer_name": customer.name if customer else "",
        "contract_id": invoice.contract_id,
        "contract_number": contract.contract_number if contract else "",
        "contract_name": contract.name if contract else "",
        "project_id": invoice.project_id,
        "project_name": project.name if project else "",
        "project_code": getattr(project, "code", ""),
        "amount": float(invoice.amount),
        "enter_amount": float(invoice.enter_amount),
        "remaining_amount": float(remaining_amount),
        "invoice_type_display": invoice.get_invoice_type_display(),
        "open_status_display": invoice.get_open_status_display(),
        "enter_status_display": invoice.get_enter_status_display(),
        "open_status": invoice.open_status,
        "enter_status": invoice.enter_status,
        "invoice_title": invoice.invoice_title,
        "invoice_tax": invoice.invoice_tax,
        "invoice_phone": invoice.invoice_phone,
        "invoice_address": invoice.invoice_address,
        "invoice_bank": invoice.invoice_bank,
        "invoice_account": invoice.invoice_account,
        "delivery": invoice.delivery,
        "remark": invoice.remark,
        "file_ids": invoice.file_ids,
        "other_file_ids": invoice.other_file_ids,
        "create_time": timestamp_to_date(invoice.create_time),
        "open_time": timestamp_to_date(invoice.open_time) if invoice.open_time else "",
        "enter_time": timestamp_to_date(invoice.enter_time)
        if invoice.enter_time
        else "",
        "check_time": timestamp_to_date(invoice.check_time)
        if invoice.check_time
        else "",
    }


def serialize_payment(payment):
    from apps.contract.models import Purchase
    from apps.inventory.models import PurchaseOrder
    from apps.project.models import Project

    expense = Expense.objects.filter(id=payment.expense_id).first()
    customer = Customer.objects.filter(id=payment.customer_id).first()
    order = (
        CustomerOrder.objects.select_related("customer")
        .filter(id=payment.order_id)
        .first()
    )
    purchase_order = PurchaseOrder.objects.filter(id=payment.purchase_order_id).first()
    purchase_contract = Purchase.objects.filter(id=payment.purchase_contract_id).first()
    project = Project.objects.filter(id=payment.project_id).first()

    relation_parts = []
    if expense:
        relation_parts.append(f"报销：{expense.code}")
    elif payment.expense_id:
        relation_parts.append(f"报销ID：{payment.expense_id}")

    effective_customer = customer or (order.customer if order and order.customer_id else None)
    if effective_customer:
        relation_parts.append(f"客户：{effective_customer.name}")
    elif payment.customer_id:
        relation_parts.append(f"客户ID：{payment.customer_id}")

    if order:
        relation_parts.append(f"订单：{order.order_number}")
    elif payment.order_id:
        relation_parts.append(f"订单ID：{payment.order_id}")

    if purchase_order:
        relation_parts.append(f"采购订单：{purchase_order.code}")
    elif payment.purchase_order_id:
        relation_parts.append(f"采购订单ID：{payment.purchase_order_id}")

    if purchase_contract:
        relation_parts.append(f"采购合同：{purchase_contract.code}")
    elif payment.purchase_contract_id:
        relation_parts.append(f"采购合同ID：{payment.purchase_contract_id}")

    if project:
        relation_parts.append(f"项目：{project.name}")
    elif payment.project_id:
        relation_parts.append(f"项目ID：{payment.project_id}")

    payment_date = payment.payment_date
    if isinstance(payment_date, str):
        payment_date = parse_datetime(payment_date) or payment_date

    return {
        "id": payment.id,
        "expense_id": payment.expense_id,
        "customer_id": payment.customer_id or (effective_customer.id if effective_customer else 0),
        "order_id": payment.order_id,
        "purchase_order_id": payment.purchase_order_id,
        "purchase_contract_id": payment.purchase_contract_id,
        "project_id": payment.project_id,
        "expense_code": expense.code if expense else "",
        "customer_name": effective_customer.name if effective_customer else "",
        "order_number": order.order_number if order else "",
        "purchase_order_code": purchase_order.code if purchase_order else "",
        "purchase_contract_code": purchase_contract.code if purchase_contract else "",
        "project_name": project.name if project else "",
        "relation_summary": " / ".join(relation_parts),
        "amount": float(payment.amount),
        "payment_date": (
            payment_date.strftime("%Y-%m-%d %H:%M:%S")
            if hasattr(payment_date, "strftime")
            else payment_date or ""
        ),
        "remark": payment.remark,
        "create_time": timestamp_to_date(payment.create_time),
    }


def serialize_income(income):
    invoice = Invoice.objects.filter(id=income.invoice_id).first()
    transaction = (
        BankTransaction.objects.select_related("account")
        .filter(related_type="income", related_id=income.id)
        .first()
    )
    invoice_detail = serialize_invoice(invoice) if invoice else None

    invoice_code = ""
    invoice_title = ""
    customer_name = ""
    invoice_amount = 0
    entered_amount = 0
    remaining_amount = 0
    if invoice_detail:
        invoice_code = invoice_detail.get("code", "")
        invoice_title = invoice_detail.get("invoice_title", "")
        customer_name = invoice_detail.get("customer_name", "")
        invoice_amount = invoice_detail.get("amount", 0)
        entered_amount = invoice_detail.get("enter_amount", 0)
        remaining_amount = invoice_detail.get("remaining_amount", 0)

    income_date = income.income_date
    if isinstance(income_date, str):
        income_date = parse_datetime(income_date) or income_date

    return {
        "id": income.id,
        "invoice_id": income.invoice_id,
        "order_id": income.order_id,
        "invoice_code": invoice_code,
        "invoice_title": invoice_title,
        "customer_name": customer_name,
        "invoice_amount": invoice_amount,
        "entered_amount": entered_amount,
        "remaining_amount": remaining_amount,
        "amount": float(income.amount),
        "income_date": (
            income_date.strftime("%Y-%m-%d %H:%M:%S")
            if hasattr(income_date, "strftime")
            else income_date or ""
        ),
        "account_name": (
            transaction.account.name
            if transaction and getattr(transaction, "account_id", 0)
            else ""
        ),
        "bank_name": (
            transaction.account.bank_name
            if transaction and getattr(transaction, "account_id", 0)
            else ""
        ),
        "transaction_no": transaction.transaction_no if transaction else "",
        "match_status_display": (
            transaction.get_match_status_display() if transaction else "未生成流水"
        ),
        "file_ids": income.file_ids,
        "remark": income.remark,
        "create_time": timestamp_to_date(income.create_time),
    }


def serialize_expense(expense):
    from apps.project.models import Project

    project = Project.objects.filter(id=expense.project_id).first()
    applicant = Admin.objects.filter(id=expense.admin_id).first()
    pay_admin = Admin.objects.filter(id=expense.pay_admin_id).first()

    return {
        "id": expense.id,
        "code": expense.code,
        "subject_id": expense.subject_id,
        "admin_id": expense.admin_id,
        "admin_name": applicant.name if applicant else "",
        "did": expense.did,
        "project_id": expense.project_id,
        "project_name": project.name if project else "",
        "income_month": expense.income_month,
        "cost": float(expense.cost),
        "check_status": expense.check_status,
        "check_status_display": expense.get_check_status_display(),
        "pay_status": expense.pay_status,
        "pay_status_display": expense.get_pay_status_display(),
        "check_flow_id": expense.check_flow_id,
        "check_step_sort": expense.check_step_sort,
        "check_uids": expense.check_uids,
        "check_last_uid": expense.check_last_uid,
        "check_history_uids": expense.check_history_uids,
        "check_copy_uids": expense.check_copy_uids,
        "pay_admin_name": pay_admin.name if pay_admin else "",
        "expense_time": timestamp_to_date(expense.expense_time),
        "create_time": timestamp_to_date(expense.create_time),
        "check_time": timestamp_to_date(expense.check_time),
        "pay_time": timestamp_to_date(expense.pay_time),
        "remark": expense.remark,
        "file_ids": expense.file_ids,
    }


def format_finance_amount(value) -> str:
    amount = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    return f"¥{amount:,.2f}"


def build_finance_statistics_context(stat_type: str, user=None) -> dict:
    today = timezone.now().date()
    month_start = today.replace(day=1)
    month_start_dt = timezone.datetime.combine(month_start, timezone.datetime.min.time())
    month_start_ts = int(month_start_dt.timestamp())

    base_context = {
        "period_text": f"统计范围：累计数据，本月窗口从 {month_start.strftime('%Y-%m-%d')} 开始",
    }

    if stat_type == "reimbursement":
        total_stats = ExpenseService.get_expense_statistics(user=user)
        month_stats = ExpenseService.get_expense_statistics(start_ts=month_start_ts, user=user)
        pending_amount = (
            (finance_scope(user, Expense.objects.all()) if user is not None else Expense.objects.all()).filter(check_status=FinanceStatus.EXPENSE_CHECK_PENDING).aggregate(
                total=Sum("cost")
            )["total"]
            or Decimal("0")
        )
        return {
            **base_context,
            "page_title": "报销统计",
            "page_subtitle": "集中看审批进度、打款情况和本月报销规模，方便财务快速判断积压点。",
            "manage_path": "/reimbursement/",
            "manage_label": "进入报销管理",
            "table_id": "reimbursementDetailTable",
            "data_path": "/reimbursement/datalist/",
            "table_columns_json": json.dumps(
                [
                    {"field": "code", "title": "报销编码", "width": 180, "fixed": "left"},
                    {"field": "cost", "title": "报销金额", "width": 120, "kind": "currency"},
                    {"field": "expense_date", "title": "报销日期", "width": 120, "align": "center"},
                    {
                        "field": "check_status_display",
                        "title": "审核状态",
                        "width": 120,
                        "kind": "text_or_empty",
                    },
                    {
                        "field": "pay_status_display",
                        "title": "打款状态",
                        "width": 120,
                        "kind": "text_or_empty",
                    },
                    {"field": "create_time", "title": "创建时间", "width": 160, "align": "center"},
                ],
                ensure_ascii=False,
            ),
            "summary_cards": [
                {
                    "label": "报销笔数",
                    "value": str(total_stats["total_count"]),
                    "note": f"本月新增 {month_stats['total_count']} 笔",
                },
                {
                    "label": "报销金额",
                    "value": format_finance_amount(total_stats["total_amount"]),
                    "note": f"本月金额 {format_finance_amount(month_stats['total_amount'])}",
                },
                {
                    "label": "待审核金额",
                    "value": format_finance_amount(pending_amount),
                    "note": f"审批中 {total_stats['processing_count']} 笔",
                },
                {
                    "label": "已打款金额",
                    "value": format_finance_amount(total_stats["paid_amount"]),
                    "note": f"待支付 {total_stats['unpaid_count']} 笔",
                },
            ],
        }

    if stat_type == "invoice":
        total_stats = InvoiceService.get_invoice_statistics(user=user)
        month_stats = InvoiceService.get_invoice_statistics(start_ts=month_start_ts, user=user)
        return {
            **base_context,
            "page_title": "发票统计",
            "page_subtitle": "把开票总额、回款完成度和状态分布放在一页里，便于核对开票与回款闭环。",
            "manage_path": "/invoice/",
            "manage_label": "进入发票管理",
            "table_id": "invoiceDetailTable",
            "data_path": "/invoice/datalist/",
            "table_columns_json": json.dumps(
                [
                    {"field": "code", "title": "发票号码", "width": 180, "fixed": "left"},
                    {"field": "customer_name", "title": "客户", "width": 180, "kind": "text_or_empty"},
                    {"field": "invoice_title", "title": "开票抬头", "minWidth": 220, "kind": "text_or_empty"},
                    {"field": "amount", "title": "发票金额", "width": 120, "kind": "currency"},
                    {"field": "open_status_display", "title": "开票状态", "width": 110, "kind": "text_or_empty"},
                    {"field": "enter_status_display", "title": "回款状态", "width": 110, "kind": "text_or_empty"},
                    {"field": "create_time", "title": "创建时间", "width": 160, "align": "center"},
                ],
                ensure_ascii=False,
            ),
            "summary_cards": [
                {
                    "label": "发票数量",
                    "value": str(total_stats["total_count"]),
                    "note": f"本月新增 {month_stats['total_count']} 张",
                },
                {
                    "label": "开票金额",
                    "value": format_finance_amount(total_stats["total_amount"]),
                    "note": f"本月新增 {format_finance_amount(month_stats['total_amount'])}",
                },
                {
                    "label": "已回款金额",
                    "value": format_finance_amount(total_stats["enter_amount"]),
                    "note": f"回款完成 {total_stats['paid_count']} 张",
                },
                {
                    "label": "待回款金额",
                    "value": format_finance_amount(total_stats["uncollected_amount"]),
                    "note": f"部分回款 {total_stats['partial_count']} 张",
                },
            ],
        }

    if stat_type == "receiveinvoice":
        total_stats = InvoiceService.get_invoice_statistics(user=user)
        month_stats = InvoiceService.get_invoice_statistics(start_ts=month_start_ts, user=user)
        return {
            **base_context,
            "page_title": "收票统计",
            "page_subtitle": "这是收票旧入口的兼容统计页，当前数据与发票记录保持一致，但展示风格已回到统一财务面板。",
            "manage_path": "/receiveinvoice/",
            "manage_label": "进入收票管理",
            "table_id": "receiveInvoiceDetailTable",
            "data_path": "/receiveinvoice/datalist/",
            "table_columns_json": json.dumps(
                [
                    {"field": "code", "title": "发票号码", "width": 180, "fixed": "left"},
                    {"field": "customer_name", "title": "客户", "width": 180, "kind": "text_or_empty"},
                    {"field": "invoice_title", "title": "开票抬头", "minWidth": 220, "kind": "text_or_empty"},
                    {"field": "amount", "title": "发票金额", "width": 120, "kind": "currency"},
                    {"field": "open_status_display", "title": "开票状态", "width": 110, "kind": "text_or_empty"},
                    {"field": "enter_status_display", "title": "处理状态", "width": 110, "kind": "text_or_empty"},
                    {"field": "create_time", "title": "创建时间", "width": 160, "align": "center"},
                ],
                ensure_ascii=False,
            ),
            "summary_cards": [
                {
                    "label": "收票数量",
                    "value": str(total_stats["total_count"]),
                    "note": f"本月新增 {month_stats['total_count']} 张",
                },
                {
                    "label": "收票金额",
                    "value": format_finance_amount(total_stats["total_amount"]),
                    "note": f"本月新增 {format_finance_amount(month_stats['total_amount'])}",
                },
                {
                    "label": "已开票",
                    "value": str(total_stats["opened_count"]),
                    "note": f"未开票 {total_stats['not_open_count']} 张",
                },
                {
                    "label": "回款完成",
                    "value": str(total_stats["paid_count"]),
                    "note": f"待回款 {total_stats['unpaid_count']} 张",
                },
            ],
        }

    if stat_type == "paymentreceive":
        total_stats = IncomeService.get_income_statistics(user=user)
        month_stats = IncomeService.get_income_statistics(start_date=month_start_dt, user=user)
        avg_amount = (total_stats["total_amount"] / total_stats["total_count"]) if total_stats["total_count"] else 0
        return {
            **base_context,
            "page_title": "收款统计",
            "page_subtitle": "从回款笔数、到账规模和本月节奏三个角度看回款情况，方便财务快速追踪现金流入。",
            "manage_path": "/paymentreceive/",
            "manage_label": "进入收款管理",
            "table_id": "paymentReceiveDetailTable",
            "data_path": "/paymentreceive/datalist/",
            "table_columns_json": json.dumps(
                [
                    {"field": "invoice_code", "title": "关联发票", "width": 180, "fixed": "left", "kind": "text_or_empty"},
                    {"field": "invoice_title", "title": "开票抬头", "minWidth": 220, "kind": "text_or_empty"},
                    {"field": "amount", "title": "收款金额", "width": 120, "kind": "currency"},
                    {"field": "income_date", "title": "收款日期", "width": 170, "align": "center"},
                    {"field": "remark", "title": "备注", "minWidth": 220, "kind": "text_or_empty"},
                    {"field": "create_time", "title": "创建时间", "width": 160, "align": "center"},
                ],
                ensure_ascii=False,
            ),
            "summary_cards": [
                {
                    "label": "收款笔数",
                    "value": str(total_stats["total_count"]),
                    "note": f"本月新增 {month_stats['total_count']} 笔",
                },
                {
                    "label": "收款金额",
                    "value": format_finance_amount(total_stats["total_amount"]),
                    "note": f"本月到账 {format_finance_amount(month_stats['total_amount'])}",
                },
                {
                    "label": "本月收款",
                    "value": format_finance_amount(month_stats["total_amount"]),
                    "note": "按自然月累计",
                },
                {
                    "label": "平均单笔",
                    "value": format_finance_amount(avg_amount),
                    "note": "累计平均值",
                },
            ],
        }

    if stat_type == "payment":
        total_stats = PaymentService.get_payment_statistics(user=user)
        month_stats = PaymentService.get_payment_statistics(start_date=month_start_dt, user=user)
        avg_amount = (total_stats["total_amount"] / total_stats["total_count"]) if total_stats["total_count"] else 0
        return {
            **base_context,
            "page_title": "付款统计",
            "page_subtitle": "从付款笔数、支出规模和关联业务摘要观察本月支出节奏，方便财务核对对外付款。",
            "manage_path": "/payment/",
            "manage_label": "进入付款管理",
            "table_id": "paymentDetailTable",
            "data_path": "/payment/datalist/",
            "table_columns_json": json.dumps(
                [
                    {"field": "relation_summary", "title": "业务关联", "minWidth": 280, "fixed": "left", "kind": "text_or_empty"},
                    {"field": "amount", "title": "付款金额", "width": 120, "kind": "currency"},
                    {"field": "payment_date", "title": "付款日期", "width": 170, "align": "center"},
                    {"field": "customer_name", "title": "客户", "width": 180, "kind": "text_or_empty"},
                    {"field": "remark", "title": "备注", "minWidth": 220, "kind": "text_or_empty"},
                    {"field": "create_time", "title": "创建时间", "width": 160, "align": "center"},
                ],
                ensure_ascii=False,
            ),
            "summary_cards": [
                {
                    "label": "付款笔数",
                    "value": str(total_stats["total_count"]),
                    "note": f"本月新增 {month_stats['total_count']} 笔",
                },
                {
                    "label": "付款金额",
                    "value": format_finance_amount(total_stats["total_amount"]),
                    "note": f"本月支出 {format_finance_amount(month_stats['total_amount'])}",
                },
                {
                    "label": "本月付款",
                    "value": format_finance_amount(month_stats["total_amount"]),
                    "note": "按自然月累计",
                },
                {
                    "label": "平均单笔",
                    "value": format_finance_amount(avg_amount),
                    "note": "累计平均值",
                },
            ],
        }

    raise Http404("未知统计类型")


class FinancePermissionMixin(PermissionRequiredMixin):
    """财务模块权限混合类"""

    permission_required = []

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' and getattr(self, 'form_class', None):
            if response.status_code in (301, 302, 303) and getattr(self, 'object', None):
                return JsonResponse({'code': 0, 'msg': '保存成功', 'id': self.object.pk})
        return response

    def form_invalid(self, form):
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 1, 'msg': '表单校验失败', 'errors': form.errors}, status=400)
        return super().form_invalid(form)

    def get_queryset(self):
        return finance_scope(self.request.user, super().get_queryset())

    def get_form(self, form_class=None):
        return scope_finance_form(self.request.user, super().get_form(form_class))

    def has_permission(self):
        if not self.permission_required:
            return True
        perms = (
            self.permission_required
            if isinstance(self.permission_required, list)
            else [self.permission_required]
        )
        return self.request.user.has_perms(perms)

