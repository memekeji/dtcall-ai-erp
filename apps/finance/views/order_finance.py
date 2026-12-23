from ._base import *  # noqa: F401,F403


class OrderFinanceRecordListView(LoginRequiredMixin, FinancePermissionMixin, View):
    """订单财务记录列表"""

    login_url = "/user/login/"
    permission_required = "finance.view_orderfinancerecord"

    def get(self, request):
        if "datalist" in request.path:
            return self.get_datalist(request)
        return render(request, "finance/order_finance_list.html")

    def get_datalist(self, request):
        try:
            status = request.GET.get("status")
            keywords = (request.GET.get("keywords") or "").strip()
            page = safe_int(request.GET.get("page"), 1)
            limit = safe_int(request.GET.get("limit"), CommonConstant.DEFAULT_PAGE_SIZE)

            queryset = finance_scope(request.user, OrderFinanceRecord.objects.all()).order_by("-create_time")

            if status:
                queryset = queryset.filter(payment_status=status)
            if keywords:
                order_ids = list(
                    CustomerOrder.objects.filter(
                        Q(order_number__icontains=keywords)
                        | Q(customer__name__icontains=keywords)
                    ).values_list("id", flat=True)
                )
                queryset = queryset.filter(order_id__in=order_ids)

            paginator = Paginator(queryset, limit)
            page_obj = paginator.get_page(page)

            order_ids = [record.order_id for record in page_obj if record.order_id]
            orders = CustomerOrder.objects.filter(id__in=order_ids).select_related("customer")
            order_map = {order.id: order for order in orders}

            data = []
            for record in page_obj:
                order = order_map.get(record.order_id)
                create_time = timestamp_to_date(record.create_time) if record.create_time else None
                data.append(
                    {
                        "id": record.id,
                        "order_id": record.order_id,
                        "order_number": order.order_number if order else f"订单{record.order_id}",
                        "customer_name": order.customer.name if order and order.customer_id else "",
                        "total_amount": float(record.total_amount),
                        "paid_amount": float(record.paid_amount),
                        "unpaid_amount": float(record.unpaid_amount),
                        "payment_status": record.payment_status,
                        "payment_status_display": record.get_payment_status_display(),
                        "due_date": (
                            record.due_date.strftime("%Y-%m-%d")
                            if record.due_date
                            else ""
                        ),
                        "create_time": (
                            create_time.strftime("%Y-%m-%d %H:%M:%S")
                            if create_time
                            else ""
                        ),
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
            logger.error(f"获取订单财务记录列表失败: {str(e)}", exc_info=True)
            return build_error_response(f"获取数据失败: {str(e)}")

