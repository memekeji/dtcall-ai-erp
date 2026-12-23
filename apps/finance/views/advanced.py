from ._base import *  # noqa: F401,F403
from .payment_receive import ADVANCED_FINANCE_CONFIG


def get_advanced_config(module):
    try:
        return ADVANCED_FINANCE_CONFIG[module]
    except KeyError as exc:
        raise Http404("财务模块不存在") from exc


def format_advanced_value(obj, field):
    if field == "customer_name":
        return getattr(obj, "_customer_name", "")
    if field == "supplier_name":
        return getattr(obj, "_supplier_name", "")
    if field == "order_number":
        return getattr(obj, "_order_number", "")
    if field == "invoice_code":
        return getattr(obj, "_invoice_code", "")
    if field == "expense_code":
        return getattr(obj, "_expense_code", "")
    if field == "contract_name":
        return getattr(obj, "_contract_name", "")
    if field == "project_name":
        return getattr(obj, "_project_name", "")
    if field == "account_name":
        return (
            obj.account.name if getattr(obj, "account_id", None) and obj.account else ""
        )
    if field.endswith("_display"):
        display_method = f"get_{field[:-8]}_display"
        if hasattr(obj, display_method):
            return getattr(obj, display_method)()
    value = getattr(obj, field)
    if callable(value):
        value = value()
    if hasattr(value, "strftime"):
        return (
            value.strftime("%Y-%m-%d %H:%M:%S")
            if hasattr(value, "hour")
            else value.strftime("%Y-%m-%d")
        )
    if hasattr(value, "quantize"):
        return float(value)
    return value


class AdvancedFinanceListView(LoginRequiredMixin, FinancePermissionMixin, View):
    """专业财务扩展列表"""

    login_url = "/user/login/"

    def dispatch(self, request, *args, **kwargs):
        self.module = kwargs.get("module")
        self.config = get_advanced_config(self.module)
        self.permission_required = self.config["permission"]
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, module):
        if "datalist" in request.path:
            return self.get_datalist(request)
        if module == "receivable" and request.path.endswith("/aging/"):
            context = build_receivable_aging_context(user=request.user)
            return render(request, "finance/receivable_aging.html", context)
        return render(
            request,
            "finance/advanced_finance_list.html",
            {
                "module": module,
                "title": self.config["title"],
                "fields": self.config["fields"],
            },
        )

    def get_datalist(self, request):
        try:
            from apps.contract.models import Purchase
            from apps.inventory.models import PurchaseOrder

            page = safe_int(request.GET.get("page"), 1)
            limit = safe_int(request.GET.get("limit"), CommonConstant.DEFAULT_PAGE_SIZE)
            keyword = request.GET.get("keyword", "").strip()
            aging_context = None
            aging_bucket = request.GET.get("aging_bucket", "").strip()
            as_of_date = timezone.now().date()
            if self.module == "receivable":
                raw_as_of_date = request.GET.get("as_of_date", "").strip()
                if raw_as_of_date:
                    try:
                        as_of_date = date.fromisoformat(raw_as_of_date)
                    except ValueError:
                        return build_error_response("统计日期格式必须为YYYY-MM-DD")
                aging_context = build_receivable_aging_context(as_of_date, user=request.user)
            queryset = (
                finance_scope(request.user, self.config["model"].objects.all()).order_by(self.config["order_by"])
            )
            if keyword:
                query = Q()
                for field in self.config["search_fields"]:
                    query |= Q(**{f"{field}__icontains": keyword})
                if self.module == "receivable":
                    query |= (
                        Q(customer_id__in=Customer.objects.filter(name__icontains=keyword).values("id"))
                        | Q(order_id__in=CustomerOrder.objects.filter(order_number__icontains=keyword).values("id"))
                        | Q(invoice_id__in=Invoice.objects.filter(code__icontains=keyword).values("id"))
                    )
                elif self.module == "payable":
                    query |= (
                        Q(supplier_id__in=Supplier.objects.filter(name__icontains=keyword).values("id"))
                        | Q(order_id__in=CustomerOrder.objects.filter(order_number__icontains=keyword).values("id"))
                        | Q(purchase_order_id__in=PurchaseOrder.objects.filter(code__icontains=keyword).values("id"))
                        | Q(purchase_contract_id__in=Purchase.objects.filter(code__icontains=keyword).values("id"))
                        | Q(expense_id__in=Expense.objects.filter(code__icontains=keyword).values("id"))
                    )
                queryset = queryset.filter(query)
            if aging_context is not None and aging_bucket:
                aging_ids = [
                    row["account"].id
                    for row in aging_context["rows"]
                    if row["bucket"] == aging_bucket
                ]
                queryset = queryset.filter(id__in=aging_ids)
            paginator = Paginator(queryset, limit)
            page_obj = paginator.get_page(page)
            objects = list(page_obj)
            aging_by_id = {
                row["account"].id: row
                for row in (aging_context["rows"] if aging_context is not None else [])
            }
            if self.module == "receivable":
                customer_ids = {obj.customer_id for obj in objects if obj.customer_id}
                order_ids = {obj.order_id for obj in objects if obj.order_id}
                invoice_ids = {obj.invoice_id for obj in objects if obj.invoice_id}
                customers = {
                    customer.id: customer.name
                    for customer in Customer.objects.filter(
                        id__in=customer_ids, delete_time=0
                    )
                }
                orders = {
                    order.id: order
                    for order in CustomerOrder.objects.filter(id__in=order_ids)
                }
                invoices = {
                    invoice.id: invoice
                    for invoice in Invoice.objects.filter(id__in=invoice_ids)
                }
                contract_ids = {
                    relation.contract_id
                    for relation in list(orders.values()) + list(invoices.values())
                    if relation.contract_id
                }
                contracts = {
                    contract.id: contract.name
                    for contract in CustomerContract.objects.filter(id__in=contract_ids)
                }
                project_ids = {
                    invoice.project_id for invoice in invoices.values() if invoice.project_id
                }
                from apps.project.models import Project

                projects = {
                    project.id: project.name
                    for project in Project.objects.filter(id__in=project_ids)
                }
                for obj in objects:
                    invoice = invoices.get(obj.invoice_id)
                    order = orders.get(obj.order_id)
                    obj._customer_name = customers.get(obj.customer_id, "")
                    obj._order_number = order.order_number if order else ""
                    obj._invoice_code = invoice.code if invoice else ""
                    obj._contract_name = contracts.get(
                        (invoice.contract_id if invoice else 0)
                        or (order.contract_id if order else 0),
                        "",
                    )
                    obj._project_name = projects.get(invoice.project_id, "") if invoice else ""
                    aging_row = aging_by_id.get(obj.id)
                    if aging_row:
                        obj.aging_bucket_label = aging_row["bucket_label"]
                        obj.overdue_days = max(
                            (as_of_date - aging_row["due_date"]).days, 0
                        ) if aging_row["due_date"] else ""
                        obj.outstanding_amount = aging_row["outstanding"]
            elif self.module == "payable":
                supplier_ids = {obj.supplier_id for obj in objects if obj.supplier_id}
                order_ids = {obj.order_id for obj in objects if obj.order_id}
                purchase_order_ids = {
                    obj.purchase_order_id for obj in objects if obj.purchase_order_id
                }
                purchase_contract_ids = {
                    obj.purchase_contract_id
                    for obj in objects if obj.purchase_contract_id
                }
                expense_ids = {obj.expense_id for obj in objects if obj.expense_id}
                suppliers = {
                    supplier.id: supplier.name
                    for supplier in Supplier.objects.filter(id__in=supplier_ids)
                }
                orders = {
                    order.id: order
                    for order in CustomerOrder.objects.filter(id__in=order_ids)
                }
                purchase_orders = {
                    order.id: order
                    for order in PurchaseOrder.objects.filter(id__in=purchase_order_ids)
                }
                purchase_contracts = {
                    contract.id: contract
                    for contract in Purchase.objects.filter(id__in=purchase_contract_ids)
                }
                expenses = {
                    expense.id: expense.code
                    for expense in Expense.objects.filter(id__in=expense_ids)
                }
                contract_ids = {
                    order.contract_id for order in orders.values() if order.contract_id
                }
                contracts = {
                    contract.id: contract.name
                    for contract in CustomerContract.objects.filter(id__in=contract_ids)
                }
                project_ids = {
                    expense.project_id for expense in Expense.objects.filter(
                        id__in=expense_ids
                    ) if expense.project_id
                }
                from apps.project.models import Project

                projects = {
                    project.id: project.name
                    for project in Project.objects.filter(id__in=project_ids)
                }
                expense_projects = {
                    expense.id: expense.project_id
                    for expense in Expense.objects.filter(id__in=expense_ids)
                }
                for obj in objects:
                    order = orders.get(obj.order_id)
                    purchase_order = purchase_orders.get(obj.purchase_order_id)
                    purchase_contract = purchase_contracts.get(obj.purchase_contract_id)
                    obj._supplier_name = suppliers.get(obj.supplier_id, "")
                    obj._order_number = (
                        order.order_number if order
                        else purchase_order.code if purchase_order else ""
                    )
                    obj._expense_code = expenses.get(obj.expense_id, "")
                    obj._contract_name = (
                        contracts.get(order.contract_id, "") if order
                        else purchase_contract.code or purchase_contract.name
                        if purchase_contract else ""
                    )
                    obj._project_name = projects.get(
                        expense_projects.get(obj.expense_id, 0), ""
                    )
            data = []
            for obj in objects:
                row = {
                    field: format_advanced_value(obj, field)
                    for field in self.config["fields"]
                }
                row["id"] = obj.id
                if self.module == "receivable":
                    row["received_by_bucket"] = {
                        key: float(value)
                        for key, value in aging_by_id.get(obj.id, {}).get(
                            "received_by_bucket", {}
                        ).items()
                    }
                data.append(row)
            return JsonResponse(
                {
                    "code": ApiResponseCode.CODE_SUCCESS,
                    "msg": "",
                    "count": paginator.count,
                    "data": data,
                    **({
                        "aging": {
                            "as_of_date": aging_context["today"].isoformat(),
                            "totals": {
                                key: {
                                    "outstanding": float(value["outstanding"]),
                                    "received": float(value["received"]),
                                }
                                for key, value in aging_context["totals"].items()
                            },
                            "missing_due_count": aging_context["missing_due_count"],
                            "missing_due_total": float(aging_context["missing_due_total"]),
                        }
                    } if aging_context is not None else {}),
                }
            )
        except Exception as e:
            logger.error(f"获取{self.config['title']}列表失败: {str(e)}", exc_info=True)
            return build_error_response(f"获取数据失败: {str(e)}")


def receivable_aging_bucket(days_overdue):
    if days_overdue <= 0:
        return "not_due"
    if days_overdue <= 7:
        return "days_1_7"
    if days_overdue <= 15:
        return "days_8_15"
    return "over_15"


def build_receivable_aging_context(today=None, user=None):
    """Show open balance by today's age and receipts by their actual arrival date."""
    from collections import defaultdict
    today = today or timezone.now().date()
    bucket_names = {
        "not_due": "未到期",
        "days_1_7": "逾期1-7天",
        "days_8_15": "逾期8-15天",
        "over_15": "逾期15天以上",
    }
    totals = {
        key: {"outstanding": Decimal("0"), "received": Decimal("0")}
        for key in bucket_names
    }
    missing_due_count = 0
    rows = []
    account_queryset = AccountsReceivable.objects.filter(amount__gt=0)
    if user is not None:
        account_queryset = finance_scope(user, account_queryset)
    accounts = list(
        account_queryset
        .exclude(status="bad_debt")
        .order_by("due_date", "id")
    )
    order_ids = {account.order_id for account in accounts if account.order_id}
    invoice_ids = {account.invoice_id for account in accounts if account.invoice_id}
    incomes_by_order = defaultdict(list)
    incomes_by_invoice = defaultdict(list)
    for income in Income.objects.filter(
        Q(order_id__in=order_ids) | Q(invoice_id__in=invoice_ids)
    ).order_by("income_date", "id"):
        if income.order_id:
            incomes_by_order[income.order_id].append(income)
        if income.invoice_id:
            incomes_by_invoice[income.invoice_id].append(income)
    verifies_by_invoice = defaultdict(list)
    for record in InvoiceVerifyRecord.objects.filter(invoice_id__in=invoice_ids).select_related(
        "income"
    ).order_by("income__income_date", "id"):
        verifies_by_invoice[record.invoice_id].append(record)
    order_map = {
        order.id: order
        for order in CustomerOrder.objects.filter(id__in=order_ids).select_related("customer")
    }
    customer_ids = {account.customer_id for account in accounts if account.customer_id}
    customers = {
        customer.id: customer.name
        for customer in Customer.objects.filter(id__in=customer_ids)
    }

    for account in accounts:
        if not account.due_date:
            missing_due_count += 1
            rows.append({
                "account": account,
                "customer_name": customers.get(account.customer_id, ""),
                "order_number": order_map.get(account.order_id).order_number if account.order_id in order_map else "",
                "due_date": None,
                "bucket": "missing_due_date",
                "bucket_label": "缺少到期日",
                "outstanding": max(account.amount - account.received_amount, Decimal("0")),
                "received_by_bucket": {key: Decimal("0") for key in bucket_names},
            })
            continue

        received_by_bucket = {key: Decimal("0") for key in bucket_names}
        payment_records = list(incomes_by_order.get(account.order_id, []))
        known_income_ids = {income.id for income in payment_records}
        for income in incomes_by_invoice.get(account.invoice_id, []):
            if income.id not in known_income_ids:
                payment_records.append(income)
                known_income_ids.add(income.id)
        verify_records = [
            record for record in verifies_by_invoice.get(account.invoice_id, [])
            if record.income_id not in known_income_ids
        ]
        events = [
            (income.income_date.date(), income.id, income.amount)
            for income in payment_records
        ] + [
            (record.income.income_date.date(), record.id, record.amount)
            for record in verify_records
        ]
        events = [event for event in events if event[0] <= today]
        event_total = sum((event[2] for event in events), Decimal("0"))
        received_total = (
            min(max(account.received_amount, Decimal("0")), event_total)
            if event_total
            else max(account.received_amount, Decimal("0"))
        )
        remaining = max(account.amount - received_total, Decimal("0"))
        age_key = receivable_aging_bucket((today - account.due_date).days)
        totals[age_key]["outstanding"] += remaining
        unallocated = received_total
        for received_date, _, amount in sorted(events):
            applied = min(max(amount, Decimal("0")), unallocated)
            if not applied:
                continue
            key = receivable_aging_bucket((received_date - account.due_date).days)
            received_by_bucket[key] += applied
            totals[key]["received"] += applied
            unallocated -= applied
        rows.append({
            "account": account,
            "customer_name": customers.get(account.customer_id, ""),
            "order_number": order_map.get(account.order_id).order_number if account.order_id in order_map else "",
            "due_date": account.due_date,
            "bucket": age_key,
            "bucket_label": bucket_names[age_key],
            "outstanding": remaining,
            "received_by_bucket": received_by_bucket,
        })

    return {
        "today": today,
        "bucket_names": bucket_names,
        "totals": totals,
        "rows": rows,
        "missing_due_count": missing_due_count,
        "missing_due_total": sum(
            (row["outstanding"] for row in rows if row["bucket"] == "missing_due_date"),
            Decimal("0"),
        ),
    }


class AdvancedFinanceCreateView(LoginRequiredMixin, FinancePermissionMixin, CreateView):
    """专业财务扩展创建"""

    login_url = "/user/login/"
    template_name = "finance/advanced_finance_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.module = kwargs.get("module")
        self.config = get_advanced_config(self.module)
        self.model = self.config["model"]
        self.form_class = self.config["form"]
        self.permission_required = self.config["add_permission"]
        self.success_url = reverse_lazy(
            "finance:advanced_finance_list", kwargs={"module": self.module}
        )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"module": self.module, "title": self.config["title"]})
        return context

    def form_valid(self, form):
        if self.module == "bank-transaction":
            self.object = AdvancedFinanceService.save_bank_transaction(form)
        elif self.module == "bank-reconciliation":
            self.object = AdvancedFinanceService.save_bank_reconciliation(
                form, self.request.user
            )
        elif self.module == "ledger-voucher":
            self.object = AdvancedFinanceService.save_ledger_voucher(
                form, self.request.user
            )
        elif self.module == "tax":
            self.object = AdvancedFinanceService.save_tax_record(form)
        elif self.module == "period-close":
            self.object = AdvancedFinanceService.save_period_close(
                form, self.request.user
            )
        elif self.module == "financial-report":
            self.object = AdvancedFinanceService.save_financial_report(
                form, self.request.user
            )
        elif self.module == "expense-accrual":
            self.object = AdvancedFinanceService.save_expense_accrual(
                form, self.request.user
            )
        else:
            self.object = form.save(commit=False)
            AdvancedFinanceService.save_with_create_time(self.object)
        return HttpResponseRedirect(self.get_success_url())


class AdvancedFinanceUpdateView(LoginRequiredMixin, FinancePermissionMixin, UpdateView):
    """专业财务扩展编辑"""

    login_url = "/user/login/"
    template_name = "finance/advanced_finance_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.module = kwargs.get("module")
        self.config = get_advanced_config(self.module)
        self.model = self.config["model"]
        self.form_class = self.config["form"]
        self.permission_required = self.config["change_permission"]
        self.success_url = reverse_lazy(
            "finance:advanced_finance_list", kwargs={"module": self.module}
        )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"module": self.module, "title": self.config["title"]})
        return context

    def form_valid(self, form):
        if self.module == "bank-transaction":
            self.object = AdvancedFinanceService.save_bank_transaction(form)
        elif self.module == "bank-reconciliation":
            self.object = AdvancedFinanceService.save_bank_reconciliation(
                form, self.request.user
            )
        elif self.module == "ledger-voucher":
            self.object = AdvancedFinanceService.save_ledger_voucher(
                form, self.request.user
            )
        elif self.module == "tax":
            self.object = AdvancedFinanceService.save_tax_record(form)
        elif self.module == "period-close":
            self.object = AdvancedFinanceService.save_period_close(
                form, self.request.user
            )
        elif self.module == "financial-report":
            self.object = AdvancedFinanceService.save_financial_report(
                form, self.request.user
            )
        elif self.module == "expense-accrual":
            self.object = AdvancedFinanceService.save_expense_accrual(
                form, self.request.user
            )
        else:
            self.object = form.save(commit=False)
            AdvancedFinanceService.save_with_create_time(self.object)
        return HttpResponseRedirect(self.get_success_url())


class AdvancedFinanceDeleteView(LoginRequiredMixin, FinancePermissionMixin, View):
    """专业财务扩展删除"""

    login_url = "/user/login/"

    def dispatch(self, request, *args, **kwargs):
        self.module = kwargs.get("module")
        self.config = get_advanced_config(self.module)
        self.permission_required = self.config["delete_permission"]
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, module):
        try:
            data = json.loads(request.body)
            obj_id = data.get("id")
            if not obj_id:
                return build_error_response("缺少ID参数")
            obj = get_object_or_404(finance_scope(request.user, self.config["model"].objects.all()), id=obj_id)
            if self.module == "bank-transaction":
                AdvancedFinanceService.delete_bank_transaction(obj)
            else:
                obj.delete()
            return JsonResponse(
                {"code": ApiResponseCode.CODE_SUCCESS, "msg": "删除成功"}
            )
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"删除{self.config['title']}失败: {str(e)}", exc_info=True)
            return build_error_response(f"删除失败: {str(e)}")

