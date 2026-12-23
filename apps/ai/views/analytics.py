from ._base import *  # noqa: F401,F403


# AI仪表盘视图
class AIDashboardView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        TemplateView):
    template_name = 'ai/dashboard.html'
    permission_required = 'ai.view_aidashboard'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # 添加仪表盘数据
        context['total_knowledge_bases'] = AIKnowledgeBase.objects.count()
        context['total_knowledge_items'] = AIKnowledgeItem.objects.count()
        context['total_sales_strategies'] = AISalesStrategy.objects.count()
        context['total_workflows'] = AIWorkflow.objects.count()
        context['total_model_configs'] = AIModelConfig.objects.count()
        return context


# AI操作日志视图
class AILogListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    model = AILog
    template_name = 'ai/log_list.html'
    context_object_name = 'logs'
    permission_required = 'ai.view_ailog'
    paginate_by = 20

    def get_queryset(self):
        return AILog.objects.select_related('user').order_by('-created_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['log_types'] = AILog.LOG_TYPES
        return context
