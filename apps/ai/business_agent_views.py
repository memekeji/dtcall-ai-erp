"""业务页面中的智能体入口，共用分析、数据权限与确认执行服务。"""
import json
import logging

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ObjectDoesNotExist
from django.http import JsonResponse
from django.shortcuts import render
from django.views import View

from apps.ai.models import AIOperation, AITask
from apps.ai.services.enterprise_agents import enterprise_agent_service as service
from apps.ai.services.operation_service import operation_service
from apps.ai.services.mcp_runtime import active_user

logger = logging.getLogger(__name__)


class BusinessAgentView(LoginRequiredMixin, View):
    # Session-bound dispatcher: each selected agent enforces its business grants.

    def get(self, request):
        try:
            agent_id = request.GET.get('agent_id', 'customer_followup_agent')
            agent = service.check_business_access(request.user, agent_id)
            if request.GET.get('mode') == 'entry':
                return JsonResponse({'success': True, 'data': {'name': agent.name}})
            action = next(item for item in agent.actions if item.execution_mode == 'analysis')
            fields = service._serialize_action(agent.id, action, user=request.user, with_options=True)['fields']
            raw_ids = request.GET.get('ids', '')
            ids = list(dict.fromkeys(int(item) for item in raw_ids.split(',') if item))
            if len(ids) > 20 or any(item <= 0 for item in ids):
                raise ValueError('每次最多处理20条有效业务记录')
            parameter = next((item['name'] for item in fields if item['name'].endswith('_id')), None)
            # URL values cannot grant access to business data or pre-fill a foreign record.
            for object_id in ids:
                if parameter:
                    service._analysis_evidence(action.handler_name, request.user, {parameter: object_id})
            bootstrap = {'agent_id': agent.id, 'name': agent.name, 'action_id': action.id,
                'fields': fields, 'ids': ids, 'parameter': parameter,
                'config': service.get_business_config(request.user, agent.id)}
            bootstrap['can_view_customer_tasks'] = request.user.has_perm('user.view_follow_record')
            bootstrap['business_page'] = service.business_page(request.user, agent.id)
            bootstrap['actions'] = {item.id: service._serialize_action(agent.id, item)
                for item in agent.actions if item.execution_mode != 'analysis'}
            recent = AITask.objects.filter(user=request.user, task_type='agent_analysis',
                status='completed', task_params__handler=action.handler_name).order_by('-id')[:20]
            history = []
            for task in recent:
                target = (task.task_params.get('params') or {}).get(parameter) if parameter else None
                if ids and str(target) not in {str(item) for item in ids}:
                    continue
                try:
                    service.check_analysis_permissions(request.user, task)
                    service._analysis_evidence(action.handler_name, request.user, task.task_params.get('params') or {})
                except PermissionError:
                    continue
                result = dict(task.result or {})
                result['executed_actions'] = list(AIOperation.objects.filter(user=request.user,
                    status='executed', preview_payload__context__analysis_task_id=task.pk
                ).values_list('preview_payload__context__analysis_action_index', flat=True))
                history.append({'params': task.task_params.get('params'), 'result': result})
            bootstrap['history'] = history
            return render(request, 'ai/business_agent.html', {'bootstrap': bootstrap})
        except (ValueError, KeyError) as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=400)
        except PermissionError as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=403)

    def post(self, request):
        try:
            if not active_user(request.user):
                raise PermissionError('当前用户已停用')
            data = json.loads(request.body or '{}')
            if not isinstance(data, dict):
                raise ValueError('请求必须为JSON对象')
            mode = data.get('mode')
            agent_id = data.get('agent_id', 'customer_followup_agent')
            agent = service.check_business_access(request.user, agent_id)
            if mode == 'config':
                result = service.save_business_config(request.user, agent_id, data.get('config'))
            elif mode == 'analyze':
                action = next(item for item in agent.actions if item.execution_mode == 'analysis')
                result = service.execute(request.user, agent_id, action.id, data.get('params') or {})
            elif mode == 'preview':
                result = service.preview_business_action(request.user, data.get('task_id'), data.get('action_index'))
            elif mode == 'confirm':
                operation = AIOperation.objects.get(pk=data.get('operation_id'), user=request.user)
                service.check_business_operation(request.user, operation)
                result = operation_service.confirm_operation(operation.pk, data.get('token'), request.user)
            else:
                raise ValueError('不支持的业务智能体操作')
            return JsonResponse({'success': result.get('success', True), 'data': result},
                status=200 if result.get('success', True) else 400)
        except PermissionError as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=403)
        except (ValueError, TypeError, KeyError, ObjectDoesNotExist) as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=400)
        except Exception:
            logger.exception('业务智能体执行失败')
            return JsonResponse({'success': False, 'message': '智能体执行失败，请查看执行记录或稍后重试'}, status=500)
