from ._base import *  # noqa: F401,F403


def expense_detail(request, id):
    """报销详情"""
    if not request.user.has_perm('finance.view_expense'):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    expense = get_object_or_404(finance_scope(request.user, Expense.objects.all()), id=id)
    return render(
        request,
        "finance/expense_detail.html",
        {"expense": expense, "detail": serialize_expense(expense)},
    )


def invoice_detail(request, id):
    """发票详情"""
    if not request.user.has_perm('finance.view_invoice'):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    invoice = get_object_or_404(finance_scope(request.user, Invoice.objects.all()), id=id)
    return render(
        request,
        "finance/invoice_detail.html",
        {"invoice": invoice, "detail": serialize_invoice(invoice)},
    )


def payment_detail(request, id):
    """付款详情"""
    if not request.user.has_perm('finance.view_payment'):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    payment = get_object_or_404(finance_scope(request.user, Payment.objects.all()), id=id)
    return render(
        request,
        "finance/payment_detail.html",
        {"payment": payment, "detail": serialize_payment(payment)},
    )


def income_detail(request, id):
    """回款详情"""
    if not request.user.has_perm('finance.view_income'):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    income = get_object_or_404(finance_scope(request.user, Income.objects.all()), id=id)
    return render(
        request,
        "finance/income_detail.html",
        {"income": income, "detail": serialize_income(income)},
    )


class ExpenseDeleteView(LoginRequiredMixin, FinancePermissionMixin, View):
    """删除报销"""
    permission_required = 'finance.delete_expense'

    def post(self, request):
        try:
            data = json.loads(request.body)
            obj_id = data.get("id")
            if not obj_id:
                return build_error_response("缺少ID参数")

            obj = get_object_or_404(finance_scope(request.user, Expense.objects.all()), id=obj_id)
            if obj.check_status not in (0, 3, 4) or Payment.objects.filter(expense_id=obj.pk).exists():
                return build_error_response("审批中、已审批或已有付款的报销不能删除")
            obj.delete()

            return JsonResponse({"code": 0, "msg": "删除成功"})
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"删除报销失败: {str(e)}", exc_info=True)
            return build_error_response(f"删除失败: {str(e)}")


class InvoiceDeleteView(LoginRequiredMixin, FinancePermissionMixin, View):
    """删除发票"""
    permission_required = 'finance.delete_invoice'

    def post(self, request):
        try:
            data = json.loads(request.body)
            obj_id = data.get("id")
            if not obj_id:
                return build_error_response("缺少ID参数")

            obj = get_object_or_404(finance_scope(request.user, Invoice.objects.all()), id=obj_id)
            if obj.open_status != FinanceStatus.INVOICE_OPEN_STATUS_NOT or Income.objects.filter(invoice_id=obj.pk).exists() or InvoiceVerifyRecord.objects.filter(invoice_id=obj.pk).exists() or InvoiceRequest.objects.filter(invoice_id=obj.pk).exists():
                return build_error_response("已开票、已有回款核销或关联申请的发票不能删除，请通过作废流程更正")
            AccountsReceivable.objects.filter(invoice_id=obj.pk, received_amount=0).delete()
            obj.delete()

            return JsonResponse({"code": 0, "msg": "删除成功"})
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"删除发票失败: {str(e)}", exc_info=True)
            return build_error_response(f"删除失败: {str(e)}")


class IncomeDeleteView(LoginRequiredMixin, FinancePermissionMixin, View):
    """删除回款"""
    permission_required = 'finance.delete_income'

    def post(self, request):
        try:
            data = json.loads(request.body)
            obj_id = data.get("id")
            if not obj_id:
                return build_error_response("缺少ID参数")

            obj = get_object_or_404(finance_scope(request.user, Income.objects.all()), id=obj_id)
            IncomeService.delete_income(obj)

            return JsonResponse({"code": 0, "msg": "删除成功"})
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"删除回款失败: {str(e)}", exc_info=True)
            return build_error_response(f"删除失败: {str(e)}")


class PaymentDeleteView(LoginRequiredMixin, FinancePermissionMixin, View):
    """删除付款"""
    permission_required = 'finance.delete_payment'

    def post(self, request):
        try:
            data = json.loads(request.body)
            obj_id = data.get("id")
            if not obj_id:
                return build_error_response("缺少ID参数")

            obj = get_object_or_404(finance_scope(request.user, Payment.objects.all()), id=obj_id)
            expense_id = obj.expense_id
            payment_id = obj.id
            order_id = obj.order_id
            purchase_order_id = obj.purchase_order_id
            purchase_contract_id = obj.purchase_contract_id
            BankTransactionService.delete_related_transaction("payment", payment_id)
            obj.delete()
            has_payment = Payment.objects.filter(expense_id=expense_id).exists()
            if expense_id and not has_payment:
                Expense.objects.filter(id=expense_id).update(
                    pay_status=FinanceStatus.PAY_STATUS_PENDING,
                    pay_admin_id=0,
                    pay_time=0,
                )
            if order_id:
                FinanceLinkageService.apply_payment_to_order(Payment(order_id=order_id))
            if purchase_order_id:
                from apps.inventory.models import PurchaseOrder

                purchase_order = PurchaseOrder.objects.filter(id=purchase_order_id).first()
                if purchase_order:
                    FinanceLinkageService.ensure_purchase_order_payable(purchase_order)
            if purchase_contract_id:
                from apps.contract.models import Purchase

                purchase_contract = Purchase.objects.filter(id=purchase_contract_id).first()
                if purchase_contract:
                    FinanceLinkageService.ensure_purchase_contract_payable(
                        purchase_contract
                    )

            return JsonResponse({"code": 0, "msg": "删除成功"})
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"删除付款失败: {str(e)}", exc_info=True)
            return build_error_response(f"删除失败: {str(e)}")
