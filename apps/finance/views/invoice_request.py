from ._base import *  # noqa: F401,F403


class InvoiceRequestListView(LoginRequiredMixin, FinancePermissionMixin, View):
    """开票申请列表"""

    login_url = "/user/login/"
    permission_required = "finance.view_invoicerequest"

    def get(self, request):
        if "datalist" in request.path:
            return self.get_datalist(request)
        return render(request, "finance/invoice_request_list.html")

    def get_datalist(self, request):
        try:
            tab = request.GET.get("tab", "0")
            page = safe_int(request.GET.get("page"), 1)
            limit = safe_int(request.GET.get("limit"), CommonConstant.DEFAULT_PAGE_SIZE)

            queryset = finance_scope(request.user, InvoiceRequest.objects.all()).order_by("-create_time")
            uid = request.user.id

            if tab == "1":
                queryset = queryset.filter(applicant_id=uid)
            elif tab == "2":
                queryset = queryset.filter(status="pending")
            elif tab == "3":
                queryset = queryset.filter(reviewer_id=uid).exclude(status="pending")

            paginator = Paginator(queryset, limit)
            page_obj = paginator.get_page(page)

            data = [serialize_invoice_request(req) for req in page_obj]

            return JsonResponse(
                {
                    "code": ApiResponseCode.CODE_SUCCESS,
                    "msg": "",
                    "count": paginator.count,
                    "data": data,
                }
            )
        except Exception as e:
            logger.error(f"获取开票申请列表失败: {str(e)}", exc_info=True)
            return build_error_response(f"获取数据失败: {str(e)}")


class InvoiceRequestCreateView(LoginRequiredMixin, FinancePermissionMixin, CreateView):
    """创建开票申请"""

    login_url = "/user/login/"
    permission_required = "finance.add_invoicerequest"
    model = InvoiceRequest
    form_class = InvoiceRequestForm
    template_name = "finance/invoice_request_form.html"
    success_url = reverse_lazy("finance:invoice_request_list")

    def get_initial(self):
        initial = super().get_initial()
        order_id = safe_int(self.request.GET.get("order_id"), 0)
        if order_id:
            order = CustomerOrder.objects.select_related("customer").filter(id=order_id).first()
            if order:
                initial.update(
                    {
                        "order_id": order.id,
                        "amount": order.amount,
                        "invoice_title": order.customer.name if order.customer_id else "",
                    }
                )
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["orders"] = CustomerOrder.objects.select_related("customer").order_by("-id")[:200]
        from apps.inventory.models import DeliveryNote
        context["delivery_notes"] = DeliveryNote.objects.filter(
            status="delivered", customer_receipt_file__gt="",
            customer_receipt_date__isnull=False,
        ).filter(
            Q(sales_order__order_type="standard")
            | (Q(sales_order__contract__check_status=2)
               & Q(sales_order__contract__sign_time__gt=0)
               & ~Q(sales_order__contract__scan_file=""))
        ).select_related("customer").order_by("-create_time")[:500]
        return context

    def form_valid(self, form):
        self.object = form.save(commit=False)
        self.object.applicant_id = self.request.user.id
        self.object.department_id = getattr(self.request.user, "did", 0) or 0
        self.object.create_time = int(time.time())
        self.object.save()
        CustomerOrder.objects.filter(id=self.object.order_id).update(
            invoice_request_status="requested",
            invoice_request_user_id=self.request.user.id,
            invoice_request_time=timezone.now(),
        )
        return HttpResponseRedirect(self.get_success_url())


class InvoiceRequestApprovalView(LoginRequiredMixin, FinancePermissionMixin, View):
    """审批开票申请"""

    login_url = "/user/login/"
    permission_required = "finance.change_invoicerequest"

    def post(self, request):
        try:
            data = json.loads(request.body)
            request_id = data.get("request_id")
            action = data.get("action")
            comment = data.get("comment", "")
            if not request_id or not action:
                return build_error_response("参数不完整")
            success, message = InvoiceRequestService.approve_request(
                int(request_id), request.user, action, comment
            )
            if not success:
                return build_error_response(message)
            return JsonResponse({"code": ApiResponseCode.CODE_SUCCESS, "msg": message})
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"审批开票申请失败: {str(e)}", exc_info=True)
            return build_error_response(f"审批失败: {str(e)}")


def invoice_request_detail(request, id):
    """开票申请详情"""
    if not request.user.has_perm('finance.view_invoicerequest'):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    invoice_request = get_object_or_404(finance_scope(request.user, InvoiceRequest.objects.all()), id=id)
    detail = serialize_invoice_request(invoice_request)
    return render(
        request,
        "finance/invoice_request_detail.html",
        {
            "invoice_request": invoice_request,
            "detail": detail,
        },
    )

