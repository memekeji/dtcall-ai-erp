from ._base import *  # noqa: F401,F403


# AI销售策略视图
class AISalesStrategyListView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AISalesStrategy
    template_name = 'ai/sales_strategy_list.html'
    context_object_name = 'sales_strategies'
    permission_required = 'ai.view_aisalesstrategy'
    paginate_by = 10

    def get_queryset(self):
        return AISalesStrategy.objects.order_by('-created_at')


class AISalesStrategyCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AISalesStrategy
    form_class = AISalesStrategyForm
    template_name = 'ai/sales_strategy_form.html'
    permission_required = 'ai.add_aisalesstrategy'
    success_url = reverse_lazy('ai:sales_strategy_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '销售策略创建成功')
        return response


class AISalesStrategyUpdateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AISalesStrategy
    form_class = AISalesStrategyForm
    template_name = 'ai/sales_strategy_form.html'
    permission_required = 'ai.change_aisalesstrategy'
    success_url = reverse_lazy('ai:sales_strategy_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '销售策略更新成功')
        return response


class AISalesStrategyDeleteView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AISalesStrategy
    template_name = 'ai/sales_strategy_confirm_delete.html'
    permission_required = 'ai.delete_aisalesstrategy'
    success_url = reverse_lazy('ai:sales_strategy_list')

    def delete(self, request, *args, **kwargs):
        response = super().delete(request, *args, **kwargs)
        messages.success(self.request, '销售策略删除成功')
        return response


# AI意图识别视图
class AIIntentRecognitionListView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIIntentRecognition
    template_name = 'ai/intent_recognition_list.html'
    context_object_name = 'intent_recognitions'
    permission_required = 'ai.view_aiintentrecognition'
    paginate_by = 10

    def get_queryset(self):
        return AIIntentRecognition.objects.order_by('-created_at')


class AIIntentRecognitionCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AIIntentRecognition
    form_class = AIIntentRecognitionForm
    template_name = 'ai/intent_recognition_form.html'
    permission_required = 'ai.add_aiintentrecognition'
    success_url = reverse_lazy('ai:intent_recognition_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '意图识别规则创建成功')
        return response


class AIIntentRecognitionUpdateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIIntentRecognition
    form_class = AIIntentRecognitionForm
    template_name = 'ai/intent_recognition_form.html'
    permission_required = 'ai.change_aiintentrecognition'
    success_url = reverse_lazy('ai:intent_recognition_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '意图识别规则更新成功')
        return response


class AIIntentRecognitionDeleteView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AIIntentRecognition
    template_name = 'ai/intent_recognition_confirm_delete.html'
    permission_required = 'ai.delete_aiintentrecognition'
    success_url = reverse_lazy('ai:intent_recognition_list')

    def delete(self, request, *args, **kwargs):
        response = super().delete(request, *args, **kwargs)
        messages.success(self.request, '意图识别规则删除成功')
        return response


# AI情绪分析视图
class AIEmotionAnalysisListView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIEmotionAnalysis
    template_name = 'ai/emotion_analysis_list.html'
    context_object_name = 'emotion_analyses'
    permission_required = 'ai.view_aiemotionanalysis'
    paginate_by = 10

    def get_queryset(self):
        return AIEmotionAnalysis.objects.order_by('-created_at')


class AIEmotionAnalysisCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AIEmotionAnalysis
    form_class = AIEmotionAnalysisForm
    template_name = 'ai/emotion_analysis_form.html'
    permission_required = 'ai.add_aiemotionanalysis'
    success_url = reverse_lazy('ai:emotion_analysis_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '情绪分析规则创建成功')
        return response


class AIEmotionAnalysisUpdateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIEmotionAnalysis
    form_class = AIEmotionAnalysisForm
    template_name = 'ai/emotion_analysis_form.html'
    permission_required = 'ai.change_aiemotionanalysis'
    success_url = reverse_lazy('ai:emotion_analysis_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '情绪分析规则更新成功')
        return response


class AIEmotionAnalysisDeleteView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AIEmotionAnalysis
    template_name = 'ai/emotion_analysis_confirm_delete.html'
    permission_required = 'ai.delete_aiemotionanalysis'
    success_url = reverse_lazy('ai:emotion_analysis_list')

    def delete(self, request, *args, **kwargs):
        response = super().delete(request, *args, **kwargs)
        messages.success(self.request, '情绪分析规则删除成功')
        return response


# AI合规规则视图
class AIComplianceRuleListView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIComplianceRule
    template_name = 'ai/compliance_rule_list.html'
    context_object_name = 'compliance_rules'
    permission_required = 'ai.view_aicompliancerule'
    paginate_by = 10

    def get_queryset(self):
        return AIComplianceRule.objects.order_by('-created_at')


class AIComplianceRuleCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AIComplianceRule
    form_class = AIComplianceRuleForm
    template_name = 'ai/compliance_rule_form.html'
    permission_required = 'ai.add_aicompliancerule'
    success_url = reverse_lazy('ai:compliance_rule_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '合规规则创建成功')
        return response


class AIComplianceRuleUpdateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIComplianceRule
    form_class = AIComplianceRuleForm
    template_name = 'ai/compliance_rule_form.html'
    permission_required = 'ai.change_aicompliancerule'
    success_url = reverse_lazy('ai:compliance_rule_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '合规规则更新成功')
        return response


class AIComplianceRuleDeleteView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AIComplianceRule
    template_name = 'ai/compliance_rule_confirm_delete.html'
    permission_required = 'ai.delete_aicompliancerule'
    success_url = reverse_lazy('ai:compliance_rule_list')

    def delete(self, request, *args, **kwargs):
        response = super().delete(request, *args, **kwargs)
        messages.success(self.request, '合规规则删除成功')
        return response


# AI自动行动触发视图
class AIActionTriggerListView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIActionTrigger
    template_name = 'ai/action_trigger_list.html'
    context_object_name = 'action_triggers'
    permission_required = 'ai.view_aiactiontrigger'
    paginate_by = 10

    def get_queryset(self):
        return AIActionTrigger.objects.order_by('-created_at')


class AIActionTriggerCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AIActionTrigger
    form_class = AIActionTriggerForm
    template_name = 'ai/action_trigger_form.html'
    permission_required = 'ai.add_aiactiontrigger'
    success_url = reverse_lazy('ai:action_trigger_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '自动行动触发创建成功')
        return response


class AIActionTriggerUpdateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIActionTrigger
    form_class = AIActionTriggerForm
    template_name = 'ai/action_trigger_form.html'
    permission_required = 'ai.change_aiactiontrigger'
    success_url = reverse_lazy('ai:action_trigger_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, '自动行动触发更新成功')
        return response


class AIActionTriggerDeleteView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AIActionTrigger
    template_name = 'ai/action_trigger_confirm_delete.html'
    permission_required = 'ai.delete_aiactiontrigger'
    success_url = reverse_lazy('ai:action_trigger_list')

    def delete(self, request, *args, **kwargs):
        response = super().delete(request, *args, **kwargs)
        messages.success(self.request, '自动行动触发删除成功')
        return response
