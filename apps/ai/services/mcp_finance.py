"""固定的财务 MCP 原生操作目录。

The runtime owns request construction and confirmation.  This module only
describes audited native endpoints and their contracts; it never dispatches a
user supplied URL or model name.
"""

from functools import partial

from django import forms
from django.apps import apps

from apps.finance import forms as finance_forms
from apps.finance.access import finance_scope, scope_finance_form


def form_schema(form_class, update=False):
    """Build a small JSON schema from the same form used by the native view."""
    form_fields = form_class.base_fields
    properties = {}
    required = []
    for name, field in form_fields.items():
        if isinstance(field, (forms.DecimalField, forms.FloatField)):
            field_type = "number"
        elif isinstance(field, forms.BooleanField):
            field_type = "boolean"
        elif isinstance(field, (forms.IntegerField, forms.ModelChoiceField)):
            field_type = "integer"
        elif isinstance(field, (forms.DateField, forms.DateTimeField)):
            field_type = "string"
        else:
            field_type = "string"
        properties[name] = {"type": field_type, "description": str(field.label or name)}
        if isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelChoiceField):
            choices = list(field.choices)
            values = [value for value, _ in choices if value != ""]
            if values:
                types = {type(value) for value in values}
                if types <= {int}:
                    properties[name]["type"] = "integer"
                elif types <= {bool}:
                    properties[name]["type"] = "boolean"
                properties[name]["enum"] = values
        if field.required and name not in getattr(form_class, "SUPPLEMENTAL_FIELDS", ()) and not update:
            required.append(name)
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def _json(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def _target(model, kwarg="pk"):
    return ("finance", model, kwarg)


def _target_queryset(user, model_name):
    return finance_scope(user, apps.get_model('finance', model_name).objects.all())


def _expense_approval_queryset(user):
    from apps.approval.services.business_approval import business_record_ids_for_scope

    queryset = apps.get_model('finance', 'Expense').objects.all()
    if user.is_superuser:
        return queryset
    return queryset.filter(pk__in=business_record_ids_for_scope(user, 'reimbursement', 'pending'))


def _advanced(module, label, model, permission, add_permission, change_permission, delete_permission, form):
    base = f"finance_advanced_{module}"
    return [
        {"name": f"{base}_list", "route": "finance:advanced_finance_datalist", "method": "GET",
         "permission": permission, "label": f"查询{label}", "schema": _json({"page": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}, "keyword": {"type": "string"}}), "params": _json({"module": {"type": "string", "const": module}}, ("module",)), "defaults": {"module": module}, "read": True},
        {"name": f"{base}_create", "route": "finance:advanced_finance_add", "method": "POST",
         "permission": add_permission, "label": f"新增{label}", "schema": form_schema(form), "form_class": form, "params": _json({"module": {"type": "string", "const": module}}, ("module",)), "defaults": {"module": module}, "read": False},
        {"name": f"{base}_update", "route": "finance:advanced_finance_edit", "method": "POST",
         "permission": change_permission, "label": f"编辑{label}", "schema": form_schema(form, update=True), "form_class": form, "target": _target(model), "params": _json({"module": {"type": "string", "const": module}, "pk": {"type": "integer", "minimum": 1}}, ("module", "pk")), "defaults": {"module": module}, "read": False},
        {"name": f"{base}_delete", "route": "finance:advanced_finance_del", "method": "POST",
         "permission": delete_permission, "label": f"删除{label}", "schema": _json({"id": {"type": "integer", "minimum": 1}}, ("id",)), "target": _target(model, "id"), "params": _json({"module": {"type": "string", "const": module}}, ("module",)), "defaults": {"module": module}, "read": False},
    ]


OPERATIONS = [
    {"name": "finance_expense_list", "route": "finance:expense_datalist", "method": "GET", "permission": "finance.view_expense", "label": "查询报销", "schema": _json({"page": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}, "tab": {"type": "string"}, "code": {"type": "string"}, "diff_time": {"type": "string"}}), "read": True},
    {"name": "finance_expense_create", "route": "finance:expense_add", "method": "POST", "permission": "finance.add_expense", "label": "新增报销", "schema": form_schema(finance_forms.ExpenseForm), "form_class": finance_forms.ExpenseForm, "read": False},
    {"name": "finance_expense_update", "route": "finance:expense_edit", "method": "POST", "permission": "finance.change_expense", "label": "编辑报销", "schema": form_schema(finance_forms.ExpenseForm, update=True), "form_class": finance_forms.ExpenseForm, "target": _target("Expense"), "params": _json({"pk": {"type": "integer", "minimum": 1}}, ("pk",)), "read": False},
    {"name": "finance_expense_submit", "route": "finance:expense_submit", "method": "POST", "permission": "finance.submit_expense", "label": "提交报销审批", "schema": _json({"expense_id": {"type": "integer", "minimum": 1}}, ("expense_id",)), "target": _target("Expense", "expense_id"), "read": False},
    {"name": "finance_expense_approve", "route": "finance:expense_approve", "method": "POST", "permission": "finance.approve_expense", "label": "审批报销", "schema": _json({"expense_id": {"type": "integer", "minimum": 1}, "action": {"type": "string", "enum": ["approved", "rejected"]}, "notes": {"type": "string"}}, ("expense_id", "action")), "target": _target("Expense", "expense_id"), "read": False},
    {"name": "finance_expense_delete", "route": "finance:expense_del", "method": "POST", "permission": "finance.delete_expense", "label": "删除报销", "schema": _json({"id": {"type": "integer", "minimum": 1}}, ("id",)), "target": _target("Expense", "id"), "read": False},
    {"name": "finance_invoice_list", "route": "finance:invoice_datalist", "method": "GET", "permission": "finance.view_invoice", "label": "查询发票", "schema": _json({"page": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}, "code": {"type": "string"}, "status": {"type": "string"}}), "read": True},
    {"name": "finance_invoice_create", "route": "finance:invoice_add", "method": "POST", "permission": "finance.add_invoice", "label": "新增发票", "schema": form_schema(finance_forms.InvoiceForm), "form_class": finance_forms.InvoiceForm, "read": False},
    {"name": "finance_invoice_update", "route": "finance:invoice_edit", "method": "POST", "permission": "finance.change_invoice", "label": "编辑发票", "schema": form_schema(finance_forms.InvoiceForm, update=True), "form_class": finance_forms.InvoiceForm, "target": _target("Invoice"), "params": _json({"pk": {"type": "integer", "minimum": 1}}, ("pk",)), "read": False},
    {"name": "finance_invoice_status", "route": "finance:invoice_status", "method": "POST", "permission": "finance.change_invoice", "label": "变更发票状态", "schema": _json({"id": {"type": "integer", "minimum": 1}, "action": {"type": "string", "enum": ["issue", "void"]}}, ("id", "action")), "target": _target("Invoice", "id"), "read": False},
    {"name": "finance_invoice_delete", "route": "finance:invoice_del", "method": "POST", "permission": "finance.delete_invoice", "label": "删除发票", "schema": _json({"id": {"type": "integer", "minimum": 1}}, ("id",)), "target": _target("Invoice", "id"), "read": False},
    {"name": "finance_income_list", "route": "finance:income_datalist", "method": "GET", "permission": "finance.view_income", "label": "查询回款", "schema": _json({"page": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}, "keywords": {"type": "string"}}), "read": True},
    {"name": "finance_income_create", "route": "finance:income_add", "method": "POST", "permission": "finance.add_income", "label": "新增回款", "schema": form_schema(finance_forms.IncomeForm), "form_class": finance_forms.IncomeForm, "read": False},
    {"name": "finance_income_delete", "route": "finance:income_del", "method": "POST", "permission": "finance.delete_income", "label": "删除回款", "schema": _json({"id": {"type": "integer", "minimum": 1}}, ("id",)), "target": _target("Income", "id"), "read": False},
    {"name": "finance_payment_list", "route": "finance:payment_datalist", "method": "GET", "permission": "finance.view_payment", "label": "查询付款", "schema": _json({"page": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}, "keywords": {"type": "string"}}), "read": True},
    {"name": "finance_payment_create", "route": "finance:payment_add", "method": "POST", "permission": "finance.add_payment", "label": "新增付款", "schema": form_schema(finance_forms.PaymentForm), "form_class": finance_forms.PaymentForm, "read": False},
    {"name": "finance_payment_update", "route": "finance:payment_edit", "method": "POST", "permission": "finance.change_payment", "label": "编辑付款", "schema": form_schema(finance_forms.PaymentForm, update=True), "form_class": finance_forms.PaymentForm, "target": _target("Payment"), "params": _json({"pk": {"type": "integer", "minimum": 1}}, ("pk",)), "read": False},
    {"name": "finance_payment_delete", "route": "finance:payment_del", "method": "POST", "permission": "finance.delete_payment", "label": "删除付款", "schema": _json({"id": {"type": "integer", "minimum": 1}}, ("id",)), "target": _target("Payment", "id"), "read": False},
    {"name": "finance_invoice_request_list", "route": "finance:invoice_request_datalist", "method": "GET", "permission": "finance.view_invoicerequest", "label": "查询开票申请", "schema": _json({"page": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}, "tab": {"type": "string"}}), "read": True},
    {"name": "finance_invoice_request_create", "route": "finance:invoice_request_add", "method": "POST", "permission": "finance.add_invoicerequest", "label": "新增开票申请", "schema": form_schema(finance_forms.InvoiceRequestForm), "form_class": finance_forms.InvoiceRequestForm, "read": False},
    {"name": "finance_invoice_request_approve", "route": "finance:invoice_request_approval", "method": "POST", "permission": "finance.change_invoicerequest", "label": "审批开票申请", "schema": _json({"request_id": {"type": "integer", "minimum": 1}, "action": {"type": "string", "enum": ["approve", "reject"]}, "comment": {"type": "string"}}, ("request_id", "action")), "target": _target("InvoiceRequest", "request_id"), "read": False},
    {"name": "finance_order_finance_list", "route": "finance:order_finance_datalist", "method": "GET", "permission": "finance.view_orderfinancerecord", "label": "查询订单财务记录", "schema": _json({"page": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}), "read": True},
    {"name": "finance_statistics", "route": "finance:finance_statistics", "method": "GET", "permission": "finance.view_statistics", "label": "查询财务统计", "schema": _json({}), "read": True},
    {"name": "finance_delivery_profit_report", "route": "finance:delivery_profit_report", "method": "GET", "permission": "finance.view_statistics", "label": "查询送货利润报表", "schema": _json({"period": {"type": "string", "pattern": "^\\d{4}-\\d{2}$"}, "customer_id": {"type": "integer", "minimum": 1}, "item_id": {"type": "integer", "minimum": 1}, "supplier_id": {"type": "integer", "minimum": 1}}, ("period",)), "read": True},
    {"name": "finance_bank_reconciliation_compare", "route": "finance:bank_reconciliation_compare", "method": "GET", "permission": "finance.view_bankreconciliation", "label": "查询银行对账比对", "schema": _json({}), "target": _target("BankReconciliation", "id"), "params": _json({"id": {"type": "integer", "minimum": 1}}, ("id",)), "read": True},
]


for _module, _label, _model, _permission, _add, _change, _delete, _form in [
    ("account", "资金账户", "FinanceAccount", "finance.view_financeaccount", "finance.add_financeaccount", "finance.change_financeaccount", "finance.delete_financeaccount", finance_forms.FinanceAccountForm),
    ("budget", "预算", "FinanceBudget", "finance.view_financebudget", "finance.add_financebudget", "finance.change_financebudget", "finance.delete_financebudget", finance_forms.FinanceBudgetForm),
    ("receivable", "应收账款", "AccountsReceivable", "finance.view_accountsreceivable", "finance.add_accountsreceivable", "finance.change_accountsreceivable", "finance.delete_accountsreceivable", finance_forms.AccountsReceivableForm),
    ("payable", "应付账款", "AccountsPayable", "finance.view_accountspayable", "finance.add_accountspayable", "finance.change_accountspayable", "finance.delete_accountspayable", finance_forms.AccountsPayableForm),
    ("bank-transaction", "银行流水", "BankTransaction", "finance.view_banktransaction", "finance.add_banktransaction", "finance.change_banktransaction", "finance.delete_banktransaction", finance_forms.BankTransactionForm),
    ("bank-reconciliation", "银行对账", "BankReconciliation", "finance.view_bankreconciliation", "finance.add_bankreconciliation", "finance.change_bankreconciliation", "finance.delete_bankreconciliation", finance_forms.BankReconciliationForm),
    ("ledger-voucher", "总账凭证", "LedgerVoucher", "finance.view_ledgervoucher", "finance.add_ledgervoucher", "finance.change_ledgervoucher", "finance.delete_ledgervoucher", finance_forms.LedgerVoucherForm),
    ("chart-account", "会计科目", "ChartOfAccount", "finance.view_chartofaccount", "finance.add_chartofaccount", "finance.change_chartofaccount", "finance.delete_chartofaccount", finance_forms.ChartOfAccountForm),
    ("voucher-line", "凭证明细", "LedgerVoucherLine", "finance.view_ledgervoucherline", "finance.add_ledgervoucherline", "finance.change_ledgervoucherline", "finance.delete_ledgervoucherline", finance_forms.LedgerVoucherLineForm),
    ("tax", "税务记录", "TaxRecord", "finance.view_taxrecord", "finance.add_taxrecord", "finance.change_taxrecord", "finance.delete_taxrecord", finance_forms.TaxRecordForm),
    ("fixed-asset", "固定资产财务档案", "FixedAsset", "finance.view_fixedasset", "finance.add_fixedasset", "finance.change_fixedasset", "finance.delete_fixedasset", finance_forms.FixedAssetForm),
    ("cost-allocation", "成本分摊", "CostAllocation", "finance.view_costallocation", "finance.add_costallocation", "finance.change_costallocation", "finance.delete_costallocation", finance_forms.CostAllocationForm),
    ("cash-flow-plan", "现金流计划", "CashFlowPlan", "finance.view_cashflowplan", "finance.add_cashflowplan", "finance.change_cashflowplan", "finance.delete_cashflowplan", finance_forms.CashFlowPlanForm),
    ("financial-ratio", "财务指标", "FinancialRatio", "finance.view_financialratio", "finance.add_financialratio", "finance.change_financialratio", "finance.delete_financialratio", finance_forms.FinancialRatioForm),
    ("expense-accrual", "费用计提", "ExpenseAccrual", "finance.view_expenseaccrual", "finance.add_expenseaccrual", "finance.change_expenseaccrual", "finance.delete_expenseaccrual", finance_forms.ExpenseAccrualForm),
    ("period-close", "期间结账", "FinancialPeriodClose", "finance.view_financialperiodclose", "finance.add_financialperiodclose", "finance.change_financialperiodclose", "finance.delete_financialperiodclose", finance_forms.FinancialPeriodCloseForm),
    ("financial-report", "财务报表", "FinancialReport", "finance.view_financialreport", "finance.add_financialreport", "finance.change_financialreport", "finance.delete_financialreport", finance_forms.FinancialReportForm),
]:
    OPERATIONS.extend(_advanced(_module, _label, _model, _permission, _add, _change, _delete, _form))

for _operation in OPERATIONS:
    _operation.setdefault("encoding", "form" if _operation.get("form_class") or _operation["method"] == "GET" else "json")
    _operation["scope"] = finance_scope
    _operation["form_scope"] = scope_finance_form
    if _operation.get('target'):
        _operation['queryset'] = partial(_target_queryset, model_name=_operation['target'][1])
    elif _operation.get('form_class') and not _operation['read']:
        _operation.update(target_model=_operation['form_class']._meta.model._meta.label, result_id='id')
    _operation["name"] = _operation["name"].replace('-', '_')

next(_item for _item in OPERATIONS if _item["name"] == "finance_invoice_request_approve")["schema"]["properties"]["action"]["enum"] = ["approved", "rejected"]
next(_item for _item in OPERATIONS if _item["name"] == "finance_expense_approve")["queryset"] = _expense_approval_queryset


EXCLUSIONS = {
    "finance_bank_transaction_import": "原生接口支持 JSON 行导入，但自动关联和创建业务记录尚未接入逐条权限及版本确认",
    "finance_bank_reconciliation_import": "原生接口支持 JSON 行导入，但候选业务记录匹配尚未接入用户数据范围及版本确认",
    "finance_bank_import_template_write": "修改系统级字段别名配置，待单独的系统配置权限与审计接入",
    "finance_batch_expense_approval": "批量写入缺少逐条目标版本确认，保留原生 UI 入口",
}


__all__ = ["OPERATIONS", "EXCLUSIONS", "form_schema"]
