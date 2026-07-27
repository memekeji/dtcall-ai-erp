import json
import logging
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from .models import Customer, FollowRecord, Contact
from .crm.permissions import get_scoped_customer
from apps.ai.services.business_result import build_business_ai_result
from apps.ai.utils.analysis_tools import default_customer_analysis_tool
from .crm.intelligence import IntelligenceQueryError, compile_query_plan, execute_query_plan

logger = logging.getLogger(__name__)


@login_required
@require_POST
def crm_natural_language_query(request):
    try:
        payload = json.loads(request.body or b'{}')
        if not isinstance(payload, dict):
            raise IntelligenceQueryError('请求必须是 JSON 对象')
        plan = compile_query_plan(payload.get('query', ''), limit=payload.get('limit', 50))
        result = execute_query_plan(request.user, plan)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'code': 400, 'msg': '请求数据不是有效 JSON'}, status=400)
    except IntelligenceQueryError as exc:
        return JsonResponse({'code': 400, 'msg': str(exc)}, status=400)
    return JsonResponse({'code': 0, 'msg': '查询成功', 'data': {'plan': plan, **result}})


def _normalize_customer_ai_result(raw_result, scenario, customer, request=None, raw_input=None):
    return build_business_ai_result(
        raw_result,
        scenario=scenario,
        source_refs=[{'type': 'customer', 'id': customer.id}],
        request=request,
        raw_input=raw_input,
    )


@login_required
def ai_customer_classification(request, customer_id):
    """
    智能客户分类API
    :param request: HTTP请求对象
    :param customer_id: 客户ID
    :return: JSON响应，包含分类结果
    """
    try:
        # 获取客户信息
        customer = get_scoped_customer(request.user, id=customer_id)

        # 获取客户的联系人信息
        contacts = Contact.objects.filter(customer=customer)
        contact_list = []
        for contact in contacts:
            contact_list.append({
                'contact_person': contact.contact_person,
                'phone': contact.phone,
                'email': contact.email,
                'position': contact.position,
                'is_primary': contact.is_primary
            })

        # 准备客户数据
        customer_data = {
            'id': customer.id,
            'name': customer.name,
            'customer_source': customer.customer_source_id,
            'grade': customer.grade_id,
            'industry': customer.industry_id,
            'area': f"{customer.province}{customer.city}",
            'customer_status': 0 if customer.discard_time == 0 else 1,  # 0: 正常, 1: 废弃
            'intent_status': customer.intent_status,
            'address': customer.address,
            'create_time': customer.create_time.strftime('%Y-%m-%d %H:%M:%S') if customer.create_time else '',
            'contacts': contact_list
        }

        # 调用AI分析工具进行客户分类
        result = default_customer_analysis_tool.classify_customer(
            customer_data)
        normalized_result = _normalize_customer_ai_result(
            result,
            'customer_classification',
            customer,
            request=request,
            raw_input=customer_data,
        )

        # 记录分析日志
        logger.info(f"客户ID {customer_id} 分类分析完成")

        return JsonResponse({
            'code': 0,
            'msg': '分析成功',
            'data': normalized_result
        })

    except Customer.DoesNotExist:
        logger.error(f"客户ID {customer_id} 不存在")
        return JsonResponse({'code': 404, 'msg': '客户不存在'}, status=404)
    except Exception as e:
        logger.error(f"客户分类分析失败: {str(e)}")
        return JsonResponse(
            {'code': 500, 'msg': f'分析失败: {str(e)}'}, status=500)


@login_required
def ai_customer_profile(request, customer_id):
    """
    智能客户画像生成API
    :param request: HTTP请求对象
    :param customer_id: 客户ID
    :return: JSON响应，包含客户画像分析结果
    """
    try:
        # 获取客户信息
        customer = get_scoped_customer(request.user, id=customer_id)

        # 获取客户的联系人信息
        contacts = Contact.objects.filter(customer=customer)
        contact_list = []
        for contact in contacts:
            contact_list.append({
                'contact_person': contact.contact_person,
                'phone': contact.phone,
                'email': contact.email,
                'position': contact.position,
                'is_primary': contact.is_primary
            })

        # 准备客户基本数据
        customer_data = {
            'id': customer.id,
            'name': customer.name,
            'customer_source': customer.customer_source_id,
            'grade': customer.grade_id,
            'industry': customer.industry_id,
            'area': f"{customer.province}{customer.city}",
            'customer_status': 0 if customer.discard_time == 0 else 1,  # 0: 正常, 1: 废弃
            'intent_status': customer.intent_status,
            'address': customer.address,
            'create_time': customer.create_time.strftime('%Y-%m-%d %H:%M:%S') if customer.create_time else '',
            'contacts': contact_list
        }

        # 获取最近的跟进记录（最多20条）
        follow_records = FollowRecord.objects.filter(
            customer=customer,
            delete_time=0
        ).order_by('-follow_time')[:20]

        follow_record_list = []
        for record in follow_records:
            follow_record_list.append({
                'follow_type': record.follow_type,
                'follow_content': record.content,
                'follow_time': record.follow_time.strftime('%Y-%m-%d %H:%M:%S') if record.follow_time else '',
                'next_follow_time': record.next_follow_time.strftime('%Y-%m-%d %H:%M:%S') if record.next_follow_time else '',
                'follow_user': record.follow_user.username if record.follow_user else ''
            })

        # 调用AI分析工具生成客户画像
        result = default_customer_analysis_tool.generate_customer_profile(
            customer_data, follow_record_list
        )
        normalized_result = _normalize_customer_ai_result(
            result,
            'customer_profile',
            customer,
            request=request,
            raw_input={'customer': customer_data, 'follow_record_count': len(follow_record_list)},
        )

        # 记录分析日志
        logger.info(f"客户ID {customer_id} 画像分析完成")

        return JsonResponse({
            'code': 0,
            'msg': '分析成功',
            'data': normalized_result
        })

    except Customer.DoesNotExist:
        logger.error(f"客户ID {customer_id} 不存在")
        return JsonResponse({'code': 404, 'msg': '客户不存在'}, status=404)
    except Exception as e:
        logger.error(f"客户画像分析失败: {str(e)}")
        return JsonResponse(
            {'code': 500, 'msg': f'分析失败: {str(e)}'}, status=500)
