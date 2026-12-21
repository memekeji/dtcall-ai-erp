import logging
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from .models import ProductionTask
from .access import production_plan_scope, production_task_scope
from apps.ai.services.business_result import build_business_ai_result
from apps.ai.utils.analysis_tools import AIAnalysisTool

logger = logging.getLogger(__name__)

class ProductionAnalysisTool(AIAnalysisTool):
    def optimize_plan(self, plan_data, tasks_data):
        prompt = f"""请对以下生产计划进行优化建议：
        生产计划: {plan_data}
        现有任务: {tasks_data}
        
        请返回JSON格式：
        1. 预估完成时间
        2. 产能瓶颈分析
        3. 优化建议 (如调整顺序、增加人员)
        """
        return self._call_ai(prompt)

default_production_analysis_tool = ProductionAnalysisTool()

def _normalize_production_ai_result(raw_result, plan, request=None, raw_input=None):
    return build_business_ai_result(
        raw_result,
        scenario='production_optimization',
        source_refs=[{'type': 'production_plan', 'id': plan.id}],
        request=request,
        raw_input=raw_input,
    )

@login_required
def ai_production_optimization(request, plan_id):
    try:
        plan = get_object_or_404(production_plan_scope(request.user), id=plan_id)
        
        plan_data = {
            'name': plan.name,
            'start_time': plan.plan_start_date.strftime('%Y-%m-%d') if plan.plan_start_date else '',
            'end_time': plan.plan_end_date.strftime('%Y-%m-%d') if plan.plan_end_date else '',
        }
        
        tasks = production_task_scope(request.user).filter(plan=plan)[:10]
        tasks_data = [{"name": t.name, "status": t.status} for t in tasks]
        
        result = default_production_analysis_tool.optimize_plan(plan_data, tasks_data)
        normalized_result = _normalize_production_ai_result(
            result,
            plan,
            request=request,
            raw_input={'plan': plan_data, 'task_count': len(tasks_data)},
        )
        
        return JsonResponse({'code': 0, 'msg': '优化建议生成成功', 'data': normalized_result})
    except Http404:
        return JsonResponse({'code': 404, 'msg': '生产计划不存在或无权访问'}, status=404)
    except Exception as e:
        logger.error(f"生产计划优化失败: {str(e)}")
        return JsonResponse({'code': 500, 'msg': f'优化失败: {str(e)}'}, status=500)
