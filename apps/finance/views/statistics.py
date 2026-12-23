from ._base import *  # noqa: F401,F403


class FinanceStatisticsView(LoginRequiredMixin, FinancePermissionMixin, View):
    """财务统计"""

    login_url = "/user/login/"
    permission_required = "finance.view_statistics"

    def get(self, request):
        try:
            stats = FinanceStatisticsService.get_dashboard_statistics(user=request.user)
            return JsonResponse({"code": ApiResponseCode.CODE_SUCCESS, "data": stats})
        except Exception as e:
            logger.error(f"获取统计数据失败: {str(e)}", exc_info=True)
            return build_error_response(f"获取统计数据失败: {str(e)}")


class ScopedStatisticsPermissionMixin(FinancePermissionMixin):
    def has_permission(self):
        return any(self.request.user.has_perm(code) for code in self.permission_required)


class ReimbursementStatisticsView(LoginRequiredMixin, ScopedStatisticsPermissionMixin, View):
    """报销统计"""

    login_url = "/user/login/"
    permission_required = ('user.view_reimbursement_record', 'finance.view_statistics')

    def get(self, request):
        return render(
            request,
            "finance/statistics/dashboard.html",
            build_finance_statistics_context("reimbursement", user=request.user),
        )


class InvoiceStatisticsView(LoginRequiredMixin, ScopedStatisticsPermissionMixin, View):
    """发票统计"""

    login_url = "/user/login/"
    permission_required = ('user.view_invoice_record', 'finance.view_statistics')

    def get(self, request):
        return render(
            request,
            "finance/statistics/dashboard.html",
            build_finance_statistics_context("invoice", user=request.user),
        )


class ReceiveInvoiceStatisticsView(LoginRequiredMixin, ScopedStatisticsPermissionMixin, View):
    """收票统计"""

    login_url = "/user/login/"
    permission_required = ('user.view_receive_invoice_record', 'finance.view_statistics')

    def get(self, request):
        return render(
            request,
            "finance/statistics/dashboard.html",
            build_finance_statistics_context("receiveinvoice", user=request.user),
        )


class PaymentReceiveStatisticsView(LoginRequiredMixin, ScopedStatisticsPermissionMixin, View):
    """收付款统计"""

    login_url = "/user/login/"
    permission_required = ('user.view_payment_receive_record', 'finance.view_statistics')

    def get(self, request):
        if request.path.endswith("/paymentreceive/statistics/"):
            from django.utils import timezone

            today = timezone.now().date()
            month_start = today.replace(day=1)
            month_start_dt = timezone.datetime.combine(month_start, timezone.datetime.min.time())
            total_stats = IncomeService.get_income_statistics(user=request.user)
            month_stats = IncomeService.get_income_statistics(start_date=month_start_dt, user=request.user)
            total_count = total_stats.get("total_count", 0)
            total_amount = total_stats.get("total_amount", 0)
            avg_amount = total_amount / total_count if total_count else 0
            return JsonResponse(
                {
                    "total_paymentreceive": total_count,
                    "total_amount": total_amount,
                    "this_month_amount": month_stats.get("total_amount", 0),
                    "avg_amount": avg_amount,
                }
            )
        return render(
            request,
            "finance/statistics/dashboard.html",
            build_finance_statistics_context("paymentreceive", user=request.user),
        )


class PaymentStatisticsView(LoginRequiredMixin, ScopedStatisticsPermissionMixin, View):
    """付款统计"""

    login_url = "/user/login/"
    permission_required = ('user.view_payment_record', 'finance.view_statistics')

    def get(self, request):
        return render(
            request,
            "finance/statistics/dashboard.html",
            build_finance_statistics_context("payment", user=request.user),
        )


class BatchApprovalView(LoginRequiredMixin, FinancePermissionMixin, View):
    """批量审批"""

    login_url = "/user/login/"
    permission_required = "finance.approve_expense"

    def post(self, request):
        try:
            data = json.loads(request.body)
            expense_ids = data.get("expense_ids", []) or data.get("ids", [])
            action = data.get("action")

            if not expense_ids or not action:
                return build_error_response("参数不完整")

            expenses = Expense.objects.filter(id__in=expense_ids).select_related('approval')
            results = []

            for expense in expenses:
                try:
                    if not expense.approval_id:
                        raise ValueError('该报销尚未提交审批')
                    from apps.approval.services.business_approval import process_business_approval
                    process_business_approval(
                        expense.approval,
                        request.user,
                        'approve' if action == 'approve' else 'reject',
                        str(data.get('comment') or ''),
                    )

                    results.append({"id": expense.id, "success": True})
                except Exception as e:
                    results.append(
                        {"id": expense.id, "success": False, "error": str(e)}
                    )

            return JsonResponse(
                {
                    "code": 0 if all(r["success"] for r in results) else 1,
                    "msg": f'成功审批 {sum(1 for r in results if r["success"])} 条记录',
                    "data": results,
                }
            )
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"批量审批失败: {str(e)}", exc_info=True)
            return build_error_response(f"批量审批失败: {str(e)}")

