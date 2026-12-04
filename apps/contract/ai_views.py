import logging
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.db.models import Q
from apps.user.department_scope import visible_department_ids
from .models import Contract
from apps.ai.services.business_result import build_business_ai_result
from apps.ai.utils.analysis_tools import default_contract_analysis_tool

logger = logging.getLogger(__name__)


def reviewable_contracts(user):
    contracts = Contract.objects.filter(delete_time=0)
    departments = visible_department_ids(user)
    if departments is None:
        return contracts
    return contracts.filter(Q(admin_id=user.pk) | Q(did__in=departments))

@login_required
def ai_contract_risk_analysis(request, contract_id):
    """
    智能合同风险分析API
    """
    try:
        contract = reviewable_contracts(request.user).get(id=contract_id)
        
        contract_data = {
            'name': contract.name,
            'amount': contract.amount,
            'content': contract.content or contract.remark,
        }
        
        result = default_contract_analysis_tool.analyze_risk(contract_data)
        normalized_result = build_business_ai_result(
            result,
            scenario='contract_risk_analysis',
            source_refs=[{'type': 'contract', 'id': contract.id}],
            request=request,
            raw_input=contract_data,
        )
        
        return JsonResponse({'code': 0, 'msg': '分析成功', 'data': normalized_result})
    except Contract.DoesNotExist:
        return JsonResponse({'code': 404, 'msg': '合同不存在'}, status=404)
    except Exception as e:
        logger.error(f"合同分析失败: {str(e)}", exc_info=True)
        return JsonResponse({'code': 500, 'msg': '分析失败，请稍后重试'}, status=500)

@login_required
def ai_contract_term_extraction(request, contract_id):
    """
    智能合同条款提取API
    """
    try:
        contract = reviewable_contracts(request.user).get(id=contract_id)
        
        content = contract.content or contract.remark
        result = default_contract_analysis_tool.extract_key_terms(content)
        normalized_result = build_business_ai_result(
            result,
            scenario='contract_term_extraction',
            source_refs=[{'type': 'contract', 'id': contract.id}],
            request=request,
            raw_input={'content_length': len(content or '')},
        )
        
        return JsonResponse({'code': 0, 'msg': '提取成功', 'data': normalized_result})
    except Contract.DoesNotExist:
        return JsonResponse({'code': 404, 'msg': '合同不存在'}, status=404)
    except Exception as e:
        logger.error(f"条款提取失败: {str(e)}", exc_info=True)
        return JsonResponse({'code': 500, 'msg': '提取失败，请稍后重试'}, status=500)
