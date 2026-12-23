from ._base import *  # noqa: F401,F403


class InvoiceListView(LoginRequiredMixin, FinancePermissionMixin, View):
    """发票列表"""

    login_url = "/user/login/"
    permission_required = "finance.view_invoice"

    def get(self, request):
        if "datalist" in request.path:
            return self.get_datalist(request)
        return render(request, "finance/invoice_list.html")

    def get_datalist(self, request):
        try:
            page = safe_int(request.GET.get("page"), 1)
            limit = safe_int(request.GET.get("limit"), CommonConstant.DEFAULT_PAGE_SIZE)

            queryset = finance_scope(request.user, Invoice.objects.all()).order_by("-create_time")

            search_code = request.GET.get("code")
            if search_code:
                queryset = queryset.filter(code__icontains=search_code)
            status = request.GET.get("status")
            if status not in (None, ""):
                queryset = queryset.filter(open_status=status)

            paginator = Paginator(queryset, limit)
            page_obj = paginator.get_page(page)

            customer_ids = [invoice.customer_id for invoice in page_obj if invoice.customer_id]
            customer_map = {
                customer.id: customer
                for customer in Customer.objects.filter(id__in=customer_ids)
            }
            data = []
            for invoice in page_obj:
                customer = customer_map.get(invoice.customer_id)
                data.append(
                    {
                        "id": invoice.id,
                        "code": invoice.code,
                        "amount": float(invoice.amount),
                        "invoice_type": invoice.invoice_type,
                        "invoice_type_display": invoice.get_invoice_type_display(),
                        "open_status": invoice.open_status,
                        "open_status_display": invoice.get_open_status_display(),
                        "enter_amount": float(invoice.enter_amount),
                        "enter_status": invoice.enter_status,
                        "enter_status_display": invoice.get_enter_status_display(),
                        "invoice_title": invoice.invoice_title,
                        "customer_id": invoice.customer_id,
                        "customer_name": customer.name if customer else "",
                        "create_time": timestamp_to_date(invoice.create_time),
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
            logger.error(f"获取发票列表失败: {str(e)}", exc_info=True)
            return build_error_response(f"获取数据失败: {str(e)}")


class InvoiceStatusView(LoginRequiredMixin, FinancePermissionMixin, View):
    """变更发票开票状态。"""

    login_url = "/user/login/"
    permission_required = "finance.change_invoice"

    def post(self, request):
        try:
            payload = json.loads(request.body or "{}")
            invoice_id = safe_int(payload.get("id"), 0)
            action = payload.get("action")
            if not invoice_id or action not in {"issue", "void"}:
                return build_error_response("参数不完整或操作无效")

            get_object_or_404(finance_scope(request.user, Invoice.objects.all()), pk=invoice_id)

            if action == "issue":
                success, message = InvoiceService.issue_invoice(invoice_id, request.user)
            else:
                success, message = InvoiceService.void_invoice(invoice_id)
            return JsonResponse({"code": 0 if success else 1, "msg": message})
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"变更发票状态失败: {str(e)}", exc_info=True)
            return build_error_response("变更发票状态失败")


class ReceiveInvoiceListView(LoginRequiredMixin, View):
    """收票列表"""

    login_url = "/user/login/"

    def get(self, request):
        return render(request, "finance/receiveinvoice_list.html")


class InvoiceCreateView(LoginRequiredMixin, FinancePermissionMixin, CreateView):
    """创建发票"""

    login_url = "/user/login/"
    permission_required = "finance.add_invoice"
    model = Invoice
    form_class = InvoiceForm
    template_name = "finance/invoice_form.html"
    success_url = reverse_lazy("finance:invoice_list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.project.models import Project

        context["customers"] = Customer.objects.order_by("-id")[:200]
        context["contracts"] = CustomerContract.objects.order_by("-id")[:200]
        context["projects"] = Project.objects.order_by("-id")[:200]
        return context

    def form_valid(self, form):
        self.object = form.save(commit=False)
        self.object.admin_id = self.request.user.id
        self.object.did = getattr(self.request.user, "did", 0) or 0
        if not self.object.create_time:
            self.object.create_time = int(time.time())
        self.object.save()
        FinanceLinkageService.sync_invoice(self.object)
        return HttpResponseRedirect(self.get_success_url())


class InvoiceUpdateView(LoginRequiredMixin, FinancePermissionMixin, UpdateView):
    """更新发票"""

    login_url = "/user/login/"
    permission_required = "finance.change_invoice"
    model = Invoice
    form_class = InvoiceForm
    template_name = "finance/invoice_form.html"
    success_url = reverse_lazy("finance:invoice_list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.project.models import Project

        context["customers"] = Customer.objects.order_by("-id")[:200]
        context["contracts"] = CustomerContract.objects.order_by("-id")[:200]
        context["projects"] = Project.objects.order_by("-id")[:200]
        return context

    def form_valid(self, form):
        self.object = form.save()
        FinanceLinkageService.sync_invoice(self.object)
        return HttpResponseRedirect(self.get_success_url())

