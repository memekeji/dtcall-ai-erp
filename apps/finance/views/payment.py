from ._base import *  # noqa: F401,F403


class PaymentListView(LoginRequiredMixin, FinancePermissionMixin, View):
    """付款列表"""

    login_url = "/user/login/"
    permission_required = "finance.view_payment"

    def get(self, request):
        if "datalist" in request.path:
            return self.get_datalist(request)
        return render(request, "finance/payment_list.html")

    def get_datalist(self, request):
        try:
            page = safe_int(request.GET.get("page"), 1)
            limit = safe_int(request.GET.get("limit"), CommonConstant.DEFAULT_PAGE_SIZE)

            queryset = finance_scope(request.user, Payment.objects.all()).order_by("-payment_date")
            keywords = (request.GET.get("keywords") or "").strip()
            if keywords:
                expense_ids = list(
                    Expense.objects.filter(code__icontains=keywords).values_list("id", flat=True)
                )
                customer_ids = list(
                    Customer.objects.filter(name__icontains=keywords).values_list("id", flat=True)
                )
                order_ids = list(
                    CustomerOrder.objects.filter(order_number__icontains=keywords).values_list(
                        "id", flat=True
                    )
                )
                queryset = queryset.filter(
                    Q(remark__icontains=keywords)
                    | Q(expense_id__in=expense_ids)
                    | Q(customer_id__in=customer_ids)
                    | Q(order_id__in=order_ids)
                )

            paginator = Paginator(queryset, limit)
            page_obj = paginator.get_page(page)

            data = [serialize_payment(payment) for payment in page_obj]

            return JsonResponse(
                {
                    "code": ApiResponseCode.CODE_SUCCESS,
                    "msg": "",
                    "count": paginator.count,
                    "data": data,
                }
            )
        except Exception as e:
            logger.error(f"获取付款列表失败: {str(e)}", exc_info=True)
            return build_error_response(f"获取数据失败: {str(e)}")


class PaymentCreateView(LoginRequiredMixin, FinancePermissionMixin, CreateView):
    """创建付款"""

    login_url = "/user/login/"
    permission_required = "finance.add_payment"
    model = Payment
    form_class = PaymentForm
    template_name = "finance/payment_form.html"
    success_url = reverse_lazy("finance:payment_list")

    def get_initial(self):
        initial = super().get_initial()
        for field in [
            "expense_id",
            "customer_id",
            "order_id",
            "purchase_order_id",
            "purchase_contract_id",
            "project_id",
        ]:
            value = safe_int(self.request.GET.get(field), 0)
            if value:
                initial[field] = value
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.contract.models import Purchase
        from apps.inventory.models import PurchaseOrder
        from apps.project.models import Project

        context["expenses"] = Expense.objects.filter(
            check_status=FinanceStatus.EXPENSE_CHECK_APPROVED,
            pay_status=FinanceStatus.PAY_STATUS_PENDING,
        ).order_by("-create_time")[:200]
        context["accounts"] = FinanceAccount.objects.filter(status="active").order_by("id")
        context["customers"] = Customer.objects.order_by("-id")[:200]
        context["orders"] = CustomerOrder.objects.select_related("customer").order_by("-id")[:200]
        context["purchase_orders"] = PurchaseOrder.objects.select_related("supplier").order_by("-id")[:200]
        context["purchase_contracts"] = Purchase.objects.order_by("-id")[:200]
        context["projects"] = Project.objects.select_related("customer").order_by("-id")[:200]
        return context

    def form_valid(self, form):
        try:
            self.object = PaymentService.create_payment(
                form.cleaned_data, self.request.user
            )
            return HttpResponseRedirect(self.get_success_url())
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)


class PaymentUpdateView(LoginRequiredMixin, FinancePermissionMixin, UpdateView):
    """编辑付款，并同步关联的资金流水。"""

    login_url = "/user/login/"
    permission_required = "finance.change_payment"
    model = Payment
    form_class = PaymentForm
    template_name = "finance/payment_form.html"
    success_url = reverse_lazy("finance:payment_list")

    def get_initial(self):
        initial = super().get_initial()
        transaction = BankTransaction.objects.filter(
            related_type="payment", related_id=self.object.id
        ).order_by("-id").first()
        if transaction:
            initial["account_id"] = transaction.account_id
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.contract.models import Purchase
        from apps.inventory.models import PurchaseOrder
        from apps.project.models import Project

        expense_ids = [self.object.expense_id] if self.object.expense_id else []
        context["expenses"] = Expense.objects.filter(
            Q(
                check_status=FinanceStatus.EXPENSE_CHECK_APPROVED,
                pay_status=FinanceStatus.PAY_STATUS_PENDING,
            )
            | Q(id__in=expense_ids)
        ).order_by("-create_time")[:200]
        context["accounts"] = FinanceAccount.objects.filter(status="active").order_by("id")
        context["customers"] = Customer.objects.order_by("-id")[:200]
        context["orders"] = CustomerOrder.objects.select_related("customer").order_by("-id")[:200]
        context["purchase_orders"] = PurchaseOrder.objects.select_related("supplier").order_by("-id")[:200]
        context["purchase_contracts"] = Purchase.objects.order_by("-id")[:200]
        context["projects"] = Project.objects.select_related("customer").order_by("-id")[:200]
        return context

    def form_valid(self, form):
        try:
            self.object = PaymentService.update_payment(
                self.object, form.cleaned_data, self.request.user
            )
            return HttpResponseRedirect(self.get_success_url())
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
