from ._base import *  # noqa: F401,F403


class IncomeListView(LoginRequiredMixin, FinancePermissionMixin, View):
    """回款列表"""

    login_url = "/user/login/"
    permission_required = "finance.view_income"

    def get(self, request):
        if "datalist" in request.path:
            return self.get_datalist(request)
        return render(request, "finance/income_list.html")

    def get_datalist(self, request):
        try:
            page = safe_int(request.GET.get("page"), 1)
            limit = safe_int(request.GET.get("limit"), CommonConstant.DEFAULT_PAGE_SIZE)

            queryset = finance_scope(request.user, Income.objects.all()).order_by("-income_date")
            keywords = (request.GET.get("keywords") or "").strip()
            if keywords:
                invoice_ids = list(
                    Invoice.objects.filter(
                        Q(code__icontains=keywords) | Q(invoice_title__icontains=keywords)
                    ).values_list("id", flat=True)
                )
                queryset = queryset.filter(
                    Q(remark__icontains=keywords) | Q(invoice_id__in=invoice_ids)
                )

            paginator = Paginator(queryset, limit)
            page_obj = paginator.get_page(page)

            invoice_ids = {income.invoice_id for income in page_obj if income.invoice_id}
            invoices = {
                invoice.id: invoice
                for invoice in Invoice.objects.filter(id__in=invoice_ids)
            }
            data = []
            for income in page_obj:
                invoice = invoices.get(income.invoice_id)
                data.append(
                    {
                        "id": income.id,
                        "invoice_id": income.invoice_id,
                        "order_id": income.order_id,
                        "invoice_code": invoice.code if invoice else "",
                        "invoice_title": invoice.invoice_title if invoice else "",
                        "amount": float(income.amount),
                        "income_date": (
                            income.income_date.strftime("%Y-%m-%d %H:%M:%S")
                            if income.income_date
                            else ""
                        ),
                        "remark": income.remark,
                        "create_time": timestamp_to_date(income.create_time),
                    }
                )

            return JsonResponse(
                {
                    "code": ApiResponseCode.CODE_SUCCESS,
                    "msg": "",
                    "count": paginator.count,
                    "data": data,
                }
            )
        except Exception as e:
            logger.error(f"获取回款列表失败: {str(e)}", exc_info=True)
            return build_error_response(f"获取数据失败: {str(e)}")


class IncomeCreateView(LoginRequiredMixin, FinancePermissionMixin, CreateView):
    """创建回款"""

    login_url = "/user/login/"
    permission_required = "finance.add_income"
    model = Income
    form_class = IncomeForm
    template_name = "finance/income_form.html"
    success_url = reverse_lazy("finance:income_list")

    def get_initial(self):
        initial = super().get_initial()
        invoice_id = safe_int(self.request.GET.get("invoice_id"), 0)
        order_id = safe_int(self.request.GET.get("order_id"), 0)
        if invoice_id:
            initial["invoice_id"] = invoice_id
        if order_id:
            initial["order_id"] = order_id
        elif invoice_id:
            linked_order_id = FinanceLinkageService.resolve_invoice_order_id(invoice_id)
            if linked_order_id:
                initial["order_id"] = linked_order_id
        delivery_note_id = safe_int(self.request.GET.get("delivery_note_id"), 0)
        if delivery_note_id:
            from apps.inventory.models import DeliveryNote
            note = DeliveryNote.objects.select_related("customer").filter(id=delivery_note_id).first()
            if note:
                initial.update({
                    "delivery_note": note.id,
                    "amount": note.total_amount,
                    "invoice_title": note.customer.name,
                })
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["invoices"] = Invoice.objects.exclude(
            enter_status=FinanceStatus.ENTER_STATUS_FULL
        ).order_by("-create_time")[:200]
        context["orders"] = CustomerOrder.objects.filter(
            order_type="sales", delete_time=0
        ).select_related("customer").order_by("-order_date", "-id")[:200]
        context["accounts"] = FinanceAccount.objects.filter(status="active").order_by("id")
        return context

    def form_valid(self, form):
        self.object = IncomeService.create_income(form.cleaned_data)
        return HttpResponseRedirect(self.get_success_url())

