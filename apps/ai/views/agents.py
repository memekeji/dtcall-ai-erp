from ._base import *  # noqa: F401,F403


class AgentCenterView(LoginRequiredMixin, TemplateView):
    """智能体中心视图"""
    template_name = 'ai/agent_center.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['center_payload'] = enterprise_agent_service.get_center_payload(self.request.user)
        return context


class AgentCenterDataView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        return JsonResponse({
            'success': True,
            'data': enterprise_agent_service.get_center_payload(request.user),
        })


class AgentCenterDetailView(LoginRequiredMixin, View):
    def get(self, request, agent_id, *args, **kwargs):
        try:
            data = enterprise_agent_service.get_agent_detail(agent_id, request.user)
            return JsonResponse({'success': True, 'data': data})
        except KeyError as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=404)


class AgentCenterExecuteView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        try:
            data = json.loads(request.body or '{}')
            if not isinstance(data, dict):
                return JsonResponse({'success': False, 'message': '请求必须为JSON对象'}, status=400)
        except json.JSONDecodeError:
            return JsonResponse({'success': False, 'message': '无效的JSON格式'}, status=400)

        try:
            result = enterprise_agent_service.execute(
                user=request.user,
                agent_id=data.get('agent_id', ''),
                action_id=data.get('action_id', ''),
                params=data.get('params') or {},
            )
        except KeyError as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=404)
        except PermissionError as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=403)
        except (TypeError, ValueError) as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=400)
        except Exception as exc:
            logger.exception('企业智能体执行失败')
            return JsonResponse({'success': False, 'message': str(exc)}, status=500)

        status = 200 if result.get('success') else 400
        return JsonResponse({'success': bool(result.get('success')), 'data': result}, status=status)


class AgentCenterRollbackView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        try:
            data = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'success': False, 'message': '无效的JSON格式'}, status=400)

        operation_id = data.get('operation_id')
        if not operation_id:
            return JsonResponse({'success': False, 'message': '缺少 operation_id'}, status=400)

        result = rollback_service.rollback_operation(operation_id, request.user)
        status = 200 if result.get('success') else 400
        return JsonResponse({'success': bool(result.get('success')), 'data': result}, status=status)
