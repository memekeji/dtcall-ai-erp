from ._base import *  # noqa: F401,F403


class FinanceIndexView(LoginRequiredMixin, View):
    """财务模块首页"""

    login_url = "/user/login/"
    redirect_field_name = "next"

    def get(self, request):
        return render(request, "finance/index.html")


class ExpenseListView(LoginRequiredMixin, FinancePermissionMixin, View):
    """报销列表"""

    login_url = "/user/login/"
    permission_required = "finance.view_expense"

    def get(self, request):
        if "datalist" in request.path:
            return self.get_datalist(request)
        return render(request, "finance/expense_list.html")

    def get_datalist(self, request):
        try:
            tab = request.GET.get("tab", "0")
            page = safe_int(request.GET.get("page"), 1)
            limit = safe_int(request.GET.get("limit"), CommonConstant.DEFAULT_PAGE_SIZE)

            queryset = finance_scope(request.user, Expense.objects.all()).order_by("-create_time")
            uid = request.user.id

            if tab == "1":
                queryset = queryset.filter(admin_id=uid)
            elif tab in ("2", "3", "4"):
                from apps.approval.services.business_approval import business_record_ids_for_scope
                scope = {"2": "pending", "3": "reviewed", "4": "cc"}[tab]
                queryset = Expense.objects.filter(pk__in=business_record_ids_for_scope(
                    request.user, 'reimbursement', scope)).order_by('-create_time')

            search_code = request.GET.get("code")
            if search_code:
                queryset = queryset.filter(code__icontains=search_code)

            diff_time = request.GET.get("diff_time") or request.GET.get("date_range")
            if diff_time and "~" in diff_time:
                start, end = diff_time.split("~")
                start_ts = int(time.mktime(time.strptime(start.strip(), "%Y-%m-%d")))
                end_ts = (
                    int(time.mktime(time.strptime(end.strip(), "%Y-%m-%d"))) + 86400
                )
                queryset = queryset.filter(expense_time__range=[start_ts, end_ts])

            paginator = Paginator(queryset, limit)
            page_obj = paginator.get_page(page)

            data = []
            for expense in page_obj:
                can_approve = bool(
                    expense.approval_id and expense.approval.tasks.filter(
                        handler=request.user, status='pending').exists())
                expense_date = (
                    timestamp_to_date(expense.expense_time, "%Y-%m-%d")
                    if expense.expense_time
                    else ""
                )
                data.append(
                    {
                        "id": expense.id,
                        "code": expense.code,
                        "cost": float(expense.cost),
                        "check_status": expense.check_status,
                        "check_status_display": expense.get_check_status_display(),
                        "approval_id": expense.approval_id or 0,
                        "can_submit": expense.check_status in (0, 3, 4),
                        "can_approve": can_approve,
                        "pay_status": expense.pay_status,
                        "pay_status_display": expense.get_pay_status_display(),
                        "income_month": expense.income_month,
                        "expense_time": expense.expense_time,
                        "expense_date": expense_date,
                        "admin_id": expense.admin_id,
                        "did": expense.did,
                        "project_id": expense.project_id,
                        "project_name": "",
                        "create_time": timestamp_to_date(expense.create_time),
                    }
                )

            project_ids = {row["project_id"] for row in data if row["project_id"]}
            if project_ids:
                from apps.project.models import Project

                project_names = dict(
                    Project.objects.filter(id__in=project_ids).values_list("id", "name")
                )
                for row in data:
                    row["project_name"] = project_names.get(row["project_id"], "")

            return JsonResponse(
                {
                    "code": ApiResponseCode.CODE_SUCCESS,
                    "msg": "",
                    "count": paginator.count,
                    "data": data,
                }
            )
        except Exception as e:
            logger.error(f"获取报销列表失败: {str(e)}", exc_info=True)
            return build_error_response(f"获取数据失败: {str(e)}")


class ReimbursementListView(LoginRequiredMixin, View):
    """报销管理（旧路由兼容）"""

    login_url = "/user/login/"

    def get(self, request):
        return render(request, "finance/expense_list.html")


class ExpenseCreateView(LoginRequiredMixin, FinancePermissionMixin, CreateView):
    """创建报销"""

    login_url = "/user/login/"
    permission_required = "finance.add_expense"
    model = Expense
    form_class = ExpenseForm
    template_name = "finance/expense_form.html"
    success_url = reverse_lazy("finance:reimbursement_list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.project.models import Project

        context["projects"] = Project.objects.order_by("-id")[:200]
        return context

    def form_valid(self, form):
        import random

        self.object = form.save(commit=False)
        self.object.admin_id = self.request.user.id
        self.object.did = getattr(self.request.user, "did", 0) or 0
        self.object.create_time = int(time.time())
        if not self.object.code:
            self.object.code = (
                f'BX{timezone.now().strftime("%Y%m%d%H%M%S")}{random.randint(1000, 9999)}'
            )
        self.object.save()
        return HttpResponseRedirect(self.get_success_url())


class ExpenseUpdateView(LoginRequiredMixin, FinancePermissionMixin, UpdateView):
    """编辑报销"""

    login_url = "/user/login/"
    permission_required = "finance.change_expense"
    model = Expense
    form_class = ExpenseForm
    template_name = "finance/expense_form.html"
    success_url = reverse_lazy("finance:reimbursement_list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.project.models import Project

        context["projects"] = Project.objects.order_by("-id")[:200]
        return context

    def form_valid(self, form):
        if self.object.check_status not in (0, 3, 4):
            form.add_error(None, "仅草稿、驳回或撤回的报销可以编辑")
            return self.form_invalid(form)
        self.object = form.save()
        return HttpResponseRedirect(self.get_success_url())


class ExpenseSubmitView(LoginRequiredMixin, FinancePermissionMixin, View):
    """提交报销审批"""

    login_url = "/user/login/"
    permission_required = "finance.submit_expense"

    def post(self, request):
        try:
            data = json.loads(request.body)
            expense_id = data.get("expense_id")

            if not expense_id:
                return build_error_response("缺少报销ID")

            expense = get_object_or_404(finance_scope(request.user, Expense.objects.all()), id=expense_id)
            if not request.user.is_superuser and expense.admin_id != request.user.pk:
                return build_error_response("仅报销申请人可以提交审批")

            if expense.check_status not in [0, 3, 4]:
                return build_error_response("当前状态不允许提交")

            from apps.approval.services.business_approval import submit_business_record
            approval = submit_business_record(expense, 'reimbursement', request.user)

            return JsonResponse(
                {"code": ApiResponseCode.CODE_SUCCESS, "msg": "提交成功", "approval_id": approval.pk}
            )
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"提交报销失败: {str(e)}", exc_info=True)
            return build_error_response(f"提交失败: {str(e)}")


class ExpenseApproveView(LoginRequiredMixin, FinancePermissionMixin, View):
    """审批报销"""

    login_url = "/user/login/"
    permission_required = "finance.approve_expense"

    def post(self, request):
        try:
            data = json.loads(request.body)
            expense_id = data.get("expense_id")
            action = data.get("action")
            notes = data.get("notes", "")

            if not expense_id or not action:
                return build_error_response("参数不完整")

            expense = get_object_or_404(Expense, id=expense_id)

            if not expense.approval_id:
                return build_error_response("该报销尚未提交审批")
            from apps.approval.services.business_approval import process_business_approval
            process_business_approval(
                expense.approval,
                request.user,
                'approve' if action == 'approved' else 'reject',
                notes,
            )

            return JsonResponse(
                {"code": ApiResponseCode.CODE_SUCCESS, "msg": "审批操作成功"}
            )
        except json.JSONDecodeError:
            return build_error_response("无效的JSON数据")
        except Exception as e:
            logger.error(f"审批报销失败: {str(e)}", exc_info=True)
            return build_error_response(f"审批失败: {str(e)}")

