from ._base import *  # noqa: F401,F403


class BankTransactionImportView(LoginRequiredMixin, FinancePermissionMixin, View):
    """银行流水导入"""

    login_url = "/user/login/"
    permission_required = "finance.add_banktransaction"

    def get(self, request):
        return render(
            request,
            "finance/bank_transaction_import.html",
            {
                "accounts": get_bank_accounts(),
                "field_aliases_json": json.dumps(
                    get_bank_import_field_aliases(), ensure_ascii=False
                ),
            },
        )

    def post(self, request):
        try:
            if request.content_type and "application/json" in request.content_type:
                payload = json.loads(request.body)
                account_id = safe_int(payload.get("account_id"), 0)
                rows = payload.get("rows") or []
                auto_create_related = bool(payload.get("auto_create_related"))
            else:
                uploaded_file = request.FILES.get("file")
                if not uploaded_file:
                    return build_error_response("请选择导入文件")
                account_id = safe_int(request.POST.get("account_id"), 0)
                rows = map_uploaded_bank_rows(read_uploaded_table(uploaded_file))
                auto_create_related = parse_bool_flag(
                    request.POST.get("auto_create_related")
                )
            if not account_id:
                return build_error_response("缺少资金账户")
            if not isinstance(rows, list) or not rows:
                return build_error_response("缺少导入流水数据")
            result = BankTransactionService.import_transactions(
                account_id=account_id,
                rows=rows,
                auto_create_related=auto_create_related,
                user=request.user,
            )
            return JsonResponse({"code": ApiResponseCode.CODE_SUCCESS, "data": result})
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except ValueError as e:
            return build_error_response(str(e))
        except Exception as e:
            logger.error(f"导入银行流水失败: {str(e)}", exc_info=True)
            return build_error_response(f"导入失败: {str(e)}")


class BankReconciliationImportView(LoginRequiredMixin, FinancePermissionMixin, View):
    """银行流水对账导入"""

    login_url = "/user/login/"
    permission_required = "finance.add_bankreconciliation"

    def get(self, request):
        return render(
            request,
            "finance/bank_reconciliation_import.html",
            {
                "accounts": get_bank_accounts(),
                "field_aliases_json": json.dumps(
                    get_bank_import_field_aliases(), ensure_ascii=False
                ),
            },
        )

    def post(self, request):
        try:
            if request.content_type and "application/json" in request.content_type:
                payload = json.loads(request.body)
                account_id = safe_int(payload.get("account_id"), 0)
                period = (payload.get("period") or "").strip()
                bank_balance = payload.get("bank_balance")
                rows = payload.get("rows") or []
            else:
                uploaded_file = request.FILES.get("file")
                if not uploaded_file:
                    return build_error_response("请选择对账文件")
                account_id = safe_int(request.POST.get("account_id"), 0)
                period = (request.POST.get("period") or "").strip()
                bank_balance = request.POST.get("bank_balance")
                rows = map_uploaded_bank_rows(read_uploaded_table(uploaded_file))
            if not account_id:
                return build_error_response("缺少资金账户")
            if not period:
                return build_error_response("缺少对账期间")
            if not isinstance(rows, list) or not rows:
                return build_error_response("缺少对账流水数据")
            result = BankTransactionService.import_reconciliation(
                account_id=account_id,
                period=period,
                rows=rows,
                bank_balance=bank_balance,
            )
            return JsonResponse({"code": ApiResponseCode.CODE_SUCCESS, "data": result})
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except ValueError as e:
            return build_error_response(str(e))
        except Exception as e:
            logger.error(f"导入银行对账失败: {str(e)}", exc_info=True)
            return build_error_response(f"导入失败: {str(e)}")


class BankReconciliationCompareView(LoginRequiredMixin, FinancePermissionMixin, View):
    """银行对账比对详情"""

    login_url = "/user/login/"
    permission_required = "finance.view_bankreconciliation"

    def get(self, request, id):
        reconciliation = get_object_or_404(BankReconciliation, id=id)
        detail = BankTransactionService.get_reconciliation_detail(reconciliation)
        return JsonResponse({"code": ApiResponseCode.CODE_SUCCESS, "data": detail})


class BankImportTemplateConfigView(LoginRequiredMixin, FinancePermissionMixin, View):
    """银行导入字段模板配置"""

    login_url = "/user/login/"
    permission_required = "finance.add_banktransaction"

    def get(self, request):
        return JsonResponse(
            {
                "code": ApiResponseCode.CODE_SUCCESS,
                "data": {"aliases": get_bank_import_field_aliases()},
            }
        )

    def post(self, request):
        try:
            payload = json.loads(request.body)
            aliases = save_bank_import_field_aliases(payload.get("aliases") or {})
            return JsonResponse(
                {
                    "code": ApiResponseCode.CODE_SUCCESS,
                    "msg": "保存成功",
                    "data": {"aliases": get_bank_import_field_aliases(), "custom_aliases": aliases},
                }
            )
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except ValueError as e:
            return build_error_response(str(e))
        except Exception as e:
            logger.error(f"保存银行导入字段模板失败: {str(e)}", exc_info=True)
            return build_error_response(f"保存失败: {str(e)}")

