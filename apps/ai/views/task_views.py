from ._base import *  # noqa: F401,F403


# AI工作流执行记录视图
class AIWorkflowExecutionListView(LoginRequiredMixin, ListView):
    """统一展示业务 AI 任务和工作流执行记录。"""
    template_name = 'ai/workflow_execution_list.html'
    context_object_name = 'task_rows'
    paginate_by = 10

    def get_queryset(self):
        from ..services.task_center_service import task_center_service

        return task_center_service.list_rows(
            self.request.user,
            status=self.request.GET.get('status', ''),
            source=self.request.GET.get('source', ''),
            keyword=self.request.GET.get('keyword', ''),
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from ..services.task_center_service import task_center_service

        all_rows = task_center_service.list_rows(self.request.user)
        context['stats'] = {
            'total': len(all_rows),
            'active': sum(row.status in {'pending', 'running'} for row in all_rows),
            'completed': sum(row.status == 'completed' for row in all_rows),
            'failed': sum(row.status == 'failed' for row in all_rows),
        }
        context['filters'] = {
            'status': self.request.GET.get('status', ''),
            'source': self.request.GET.get('source', ''),
            'keyword': self.request.GET.get('keyword', ''),
        }
        return context


class AIWorkflowExecutionDetailView(LoginRequiredMixin, TemplateView):
    """统一任务详情，兼容旧工作流详情地址。"""
    template_name = 'ai/workflow_execution_detail.html'

    def get_context_data(self, **kwargs):
        from ..services.task_center_service import TaskCenterError, task_center_service

        context = super().get_context_data(**kwargs)
        source = kwargs.get('source') or 'workflow'
        try:
            row, task_object = task_center_service.get_row(
                f'{source}:{kwargs.get("pk")}', self.request.user
            )
        except TaskCenterError as exc:
            from django.http import Http404
            raise Http404(str(exc)) from exc
        context['task_row'] = row
        context['task_object'] = task_object
        context['is_business_task'] = source == 'business'
        return context


class AITaskCenterActionView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        from ..services.task_center_service import TaskCenterError, task_center_service

        try:
            payload = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'success': False, 'message': '请求格式无效'}, status=400)

        try:
            action = payload.get('action')
            if action == 'cancel':
                task_center_service.cancel(payload.get('task_key'), request.user)
                message = '取消请求已提交'
            elif action == 'retry':
                task_center_service.retry(payload.get('task_key'), request.user)
                message = '重试任务已创建'
            else:
                raise TaskCenterError('不支持的任务操作')
        except TaskCenterError as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=400)
        except Exception:
            logger.exception('AI任务操作失败')
            return JsonResponse({'success': False, 'message': '任务操作失败，请稍后重试'}, status=500)
        return JsonResponse({'success': True, 'message': message})
