# 标准库导入
import json
import logging
import os
import time
import uuid
import ast
import csv
import io
import operator
import re
import requests
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, date
from urllib.parse import urlsplit, urlunsplit

# Django核心导入
from django.apps import apps as django_apps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.db.models import Prefetch, Q, Count
from django.http import JsonResponse, HttpResponseRedirect, HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_POST
from django.views.generic import (
    View, ListView, CreateView, DetailView, 
    UpdateView, DeleteView, TemplateView
)

# 系统日志导入
from apps.user.models import SystemLog, SystemConfiguration
from apps.common.cache_service import SystemCache
from apps.common.constants import CUSTOMER_INDUSTRY_CHOICES
from apps.common.services import CommonService
from apps.common.views_utils import get_pagination_params
from apps.system.config_service import config_service
from apps.crm.models import Quote, SalesActivity, SalesTask
from apps.customer.access import visible_customer_queryset

# 本地应用导入
from ..models import (
    Customer, CustomerGrade, CustomerSource, CustomerIntent, SpiderTask, 
    Contact, FollowRecord, CallRecord, CustomerField, CustomerCustomFieldValue,
    CustomerOrder, CustomerContract, CustomerOrderCustomFieldValue, FollowField,
    OrderField
)
# 财务模块导入
# 用户模型导入
from apps.user.models.admin import Admin
from ..forms import CustomerForm, ContactFormSet, CustomerFieldForm, FollowFieldForm, OrderFieldForm
from ..forms import CustomerSourceForm, CustomerGradeForm, CustomerIntentForm
from ..serializers import CustomerFieldSerializer
from ..crm.permissions import (
    customer_scope,
    exact_legacy_share_ids,
    get_scoped_customer,
    opportunity_scope,
)
from ..crm.services import opportunity_risk_signals

from ._logging import logger
from .public_profile import _get_sip_server_url, _sip_connection_error_message, _sip_get


class CallRecordListView(LoginRequiredMixin, TemplateView):
    """拨号记录列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    template_name = 'customer/call_record_list.html'

class CallRecordListDataView(LoginRequiredMixin, View):
    """拨号记录列表数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        from ..models import CallRecord
        from django.db.models import Count, Sum, Q
        from django.utils import timezone
        
        # 获取当前用户的拨号记录
        queryset = CallRecord.objects.filter(create_user=request.user)
        
        # 处理搜索条件
        search = request.GET.get('search', '')
        if search:
            queryset = queryset.filter(Q(phone__icontains=search) | Q(customer_name__icontains=search))
        
        # 处理分页
        page = int(request.GET.get('page', 1))
        limit = CommonService.get_page_size(request, 20)
        start = (page - 1) * limit
        end = start + limit
        
        # 获取总记录数
        total_count = queryset.count()
        
        # 获取分页数据
        call_records = list(queryset.order_by('-call_time')[start:end].values())
        
        # 获取所有电话号码的拨号次数
        phone_call_counts = CallRecord.objects.filter(create_user=request.user).values('phone').annotate(
            total_count=Count('id')
        )
        
        # 构建电话号码到拨号次数的映射
        call_count_map = {item['phone']: item['total_count'] for item in phone_call_counts}
        
        # 为每条记录添加累计拨号次数
        for record in call_records:
            record['call_count'] = call_count_map.get(record['phone'], 0)
            
            # 格式化通话状态
            status_map = {
                0: '未接通',
                1: '已通话',
                2: '呼叫失败',
                3: '通话中'
            }
            record['status'] = status_map.get(record['status'], '未知')
            
            # 格式化通话时长（秒转分:秒）
            duration = record['duration']
            minutes = duration // 60
            seconds = duration % 60
            record['duration'] = f'{minutes:02d}:{seconds:02d}'
            
            # 格式化拨号时间
            call_time = record['call_time']
            from datetime import datetime
            from django.utils.timezone import make_aware, get_current_timezone, is_aware
            
            try:
                if isinstance(call_time, str):
                    # 如果已经是字符串，解析并转换为上海时间
                    if call_time.endswith('Z'):
                        # UTC时间字符串
                        try:
                            # 解析带毫秒的UTC时间字符串
                            utc_time = datetime.strptime(call_time, '%Y-%m-%dT%H:%M:%S.%fZ')
                        except ValueError:
                            # 解析不带毫秒的UTC时间字符串
                            utc_time = datetime.strptime(call_time, '%Y-%m-%dT%H:%M:%SZ')
                        
                        # 转换为带时区的datetime对象
                        aware_time = make_aware(utc_time)
                        # 转换为上海时间
                        local_time = aware_time.astimezone(get_current_timezone())
                        # 格式化本地时间
                        record['call_time'] = local_time.strftime('%Y-%m-%d %H:%M:%S')
                    else:
                        # 非UTC时间字符串，尝试解析
                        try:
                            # 尝试解析为datetime对象
                            dt = datetime.strptime(call_time, '%Y-%m-%d %H:%M:%S')
                            # 格式化时间
                            record['call_time'] = dt.strftime('%Y-%m-%d %H:%M:%S')
                        except ValueError:
                            # 解析失败，直接使用
                            record['call_time'] = call_time
                else:
                    # 直接格式化时间
                    if is_aware(call_time):
                        # 带时区的datetime对象，转换为本地时间
                        local_time = call_time.astimezone(get_current_timezone())
                        record['call_time'] = local_time.strftime('%Y-%m-%d %H:%M:%S')
                    else:
                        # 不带时区的datetime对象，直接格式化
                        record['call_time'] = call_time.strftime('%Y-%m-%d %H:%M:%S')
            except Exception as e:
                # 记录错误并使用当前时间
                logger.error(f'时间格式化错误: {e}, 原始时间: {call_time}')
                # 使用当前时间作为替代
                record['call_time'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        # 获取统计数据
        today = timezone.now().date()
        today_start = timezone.datetime(today.year, today.month, today.day, 0, 0, 0)
        
        # 今日拨号总数量
        today_call_count = CallRecord.objects.filter(
            create_user=request.user,
            call_time__gte=today_start
        ).count()
        
        # 系统累计拨号总数量
        total_call_count = CallRecord.objects.filter(create_user=request.user).count()
        
        # 今日通话总时长（秒）
        today_duration = CallRecord.objects.filter(
            create_user=request.user,
            call_time__gte=today_start,
            status=1  # 已接通
        ).aggregate(total_duration=Sum('duration'))['total_duration'] or 0
        
        # 系统累计通话总时长（秒）
        total_duration = CallRecord.objects.filter(
            create_user=request.user,
            status=1  # 已接通
        ).aggregate(total_duration=Sum('duration'))['total_duration'] or 0
        
        # 今日沟通客户总数
        today_unique_customers = CallRecord.objects.filter(
            create_user=request.user,
            call_time__gte=today_start
        ).values('customer_id').distinct().count()
        
        # 返回响应，包含统计信息和记录数据
        return JsonResponse({
            'code': 0,
            'msg': '',
            'count': total_count,
            'data': call_records,
            'statistics': {
                'today_call_count': today_call_count,
                'total_call_count': total_call_count,
                'today_duration': today_duration,
                'total_duration': total_duration,
                'today_unique_customers': today_unique_customers
            }
        })

# 批量导入相关功能
from django.core.cache import cache
@login_required
@require_POST
def sip_call(request):
    """SIP拨号接口"""
    import time
    from django.http import JsonResponse
    from ..models import CallRecord
    
    params = {}
    lycc_url = ''
    try:
        phone = request.POST.get('phone')
        customer_id = request.POST.get('customer_id')
        customer_name = request.POST.get('customer_name', '')
        
        if not phone:
            return JsonResponse({'code': 1, 'msg': '电话号码不能为空'})
        
        sip_account = request.user.sip_account
        sip_password = request.user.sip_password
        
        if not sip_account or not sip_password:
            return JsonResponse({'code': 1, 'msg': '当前用户未配置SIP账号信息，请联系管理员'})
        
        lycc_url = _get_sip_server_url()
        params = {
            'op': 'callout',
            'Exten': sip_account,
            'phone': phone,
            'flowid': f"{request.user.id}_{int(time.time() * 1000)}"
        }

        response = _sip_get(lycc_url, params=params, timeout=10)
        result = response.text.strip()
        
        # 解析LYCC系统的返回结果
        if result == '100':
            # 呼叫成功，记录拨号记录
            call_record = CallRecord.objects.create(
                create_user=request.user,
                customer_id=customer_id if customer_id else None,
                customer_name=customer_name,
                phone=phone,
                status=3,  # 3表示通话中
                flow_id=params['flowid']  # 保存flow_id
            )
            return JsonResponse({'code': 0, 'msg': '呼叫成功', 'call_id': call_record.id})
        else:
            # 呼叫失败，记录失败原因
            error_map = {
                '101': '分机号不存在',
                '102': '没有空闲的线路',
                '103': '参数错误',
                '104': '外呼失败',
                '105': '分机未注册',
                '500': '其他错误'
            }
            
            error_msg = error_map.get(result, f'未知错误: {result}')
            
            CallRecord.objects.create(
                create_user=request.user,
                customer_id=customer_id if customer_id else None,
                customer_name=customer_name,
                phone=phone,
                status=2,  # 2表示拨号失败
                flow_id=params['flowid']  # 保存flow_id
            )
            return JsonResponse({'code': 1, 'msg': f'呼叫失败: {error_msg} (错误码: {result})', 'result_code': result, 'error_message': error_msg})
            
    except requests.exceptions.ConnectionError:
        try:
            CallRecord.objects.create(
                create_user=request.user,
                customer_id=customer_id if customer_id else None,
                customer_name=customer_name,
                phone=phone,
                status=2,
                flow_id=params.get('flowid', '')
            )
        except Exception as create_error:
            logger.error(f'创建拨号记录失败: {str(create_error)}')
        return JsonResponse({'code': 1, 'msg': _sip_connection_error_message(lycc_url or _get_sip_server_url())})
    except requests.exceptions.Timeout:
        try:
            CallRecord.objects.create(
                create_user=request.user,
                customer_id=customer_id if customer_id else None,
                customer_name=customer_name,
                phone=phone,
                status=2,
                flow_id=params.get('flowid', '')
            )
        except Exception as create_error:
            logger.error(f'创建拨号记录失败: {str(create_error)}')
        return JsonResponse({'code': 1, 'msg': f'SIP服务器请求超时：{lycc_url or _get_sip_server_url()} 响应超时，请检查服务状态和网络链路。'})
    except Exception as e:
        # 记录异常信息
        try:
            CallRecord.objects.create(
                create_user=request.user,
                customer_id=customer_id if customer_id else None,
                customer_name=customer_name,
                phone=phone,
                status=2,  # 2表示拨号失败
                flow_id=params.get('flowid', '')  # 保存flow_id
            )
        except Exception as create_error:
            logger.error(f'创建拨号记录失败: {str(create_error)}')
        return JsonResponse({'code': 1, 'msg': f'呼叫失败: {str(e)}'})

@login_required
def update_call_status(request):
    """更新通话状态"""
    import json
    import datetime
    from django.http import JsonResponse
    from django.utils import timezone
    from ..models import CallRecord
    
    lycc_url = ''
    try:
        # 从当前用户获取所有通话记录
        all_calls = CallRecord.objects.filter(
            create_user=request.user
        )
        
        # 调用LYCC系统的外呼记录接口，获取最新的通话状态
        lycc_url = _get_sip_server_url()
        params = {
            'op': 'outlist',
            'WorkerID': request.user.sip_account  # 使用SIP账号作为员工工号
        }
        
        response = _sip_get(lycc_url, params=params, timeout=10)
        call_records_data = []
        
        # 尝试解析响应
        if response.text:
            try:
                # 预处理响应：去除前后空白字符，然后转义反斜杠
                raw_text = response.text.strip()
                # 替换所有反斜杠为双反斜杠以符合JSON规范
                fixed_text = raw_text.replace('\\', '\\\\')
                call_records_data = json.loads(fixed_text)
            except json.JSONDecodeError:
                # 如果解析失败，记录错误（只记录前100字符避免日志过大）
                logger.error(f'LYCC接口返回数据格式错误: {response.text[:100]}...')
        
        # 更新本地记录的状态
        updated_count = 0
        
        # 1. 先处理所有通话记录，尝试从LYCC获取最新状态
        if call_records_data:
            # 遍历所有本地记录
            for local_call in all_calls:
                # 查找对应的远程记录
                for remote_call in call_records_data:
                    # 根据flow_id或电话号码匹配（使用CallerID和CalleeID字段）
                    if (remote_call.get('FlowNo') == local_call.flow_id or 
                        remote_call.get('CallerID') == local_call.phone or 
                        remote_call.get('CalleeID') == local_call.phone):
                        
                        # 更新本地状态和时长
                        # 完整的状态映射，包括数值结果（根据文档第237行）
                        status_map = {
                            # 字符串状态
                            '呼叫中': 3,      # 3表示通话中
                            '通话中': 3,
                            '未接通': 0,      # 0表示未接通
                            '已通话': 1,      # 1表示已通话
                            '通话完成': 1,    # 通话完成对应已通话
                            '呼叫失败': 2,    # 2表示呼叫失败
                            '通话结束': 1,    # 通话结束对应已通话
                            # 数值状态（根据文档第237行）
                            0: 0,    # 0呼叫排队中 → 未接通
                            1: 3,    # 1呼叫中 → 通话中
                            3: 1,    # 3呼叫成功 → 已通话
                            4: 2,    # 4呼叫失败 → 呼叫失败
                            6: 1,    # 6已转人工 → 已通话
                            7: 2,    # 7转人工失败 → 呼叫失败
                            8: 3     # 8转人工呼叫中 → 通话中
                        }
                        
                        # 获取远程状态，根据文档可能的字段名
                        remote_status = remote_call.get('Status', '') or remote_call.get('Result', '')
                        
                        # 尝试将状态转换为数值，处理字符串状态和数值状态
                        try:
                            # 尝试转换为整数
                            remote_status = int(remote_status)
                        except (ValueError, TypeError):
                            # 如果转换失败，保持为字符串
                            pass
                        
                        # 获取新状态
                        new_status = status_map.get(remote_status, local_call.status)
                        
                        # 获取通话时长，根据文档可能的字段名
                        duration = remote_call.get('Hold', 0) or remote_call.get('Duration', 0)
                        
                        # 确保时长是整数
                        try:
                            duration = int(duration)
                        except (ValueError, TypeError):
                            duration = 0
                        
                        # 计算实际通话时长
                        if local_call.status == 3 and new_status != 3:  # 通话结束
                            # 计算从拨号时间到现在的时间差
                            from django.utils import timezone
                            now = timezone.now()
                            call_duration = int((now - local_call.call_time).total_seconds())
                            # 确保时长大于0
                            if call_duration > 0:
                                duration = call_duration
                        
                        # 只有当状态或时长有变化时才更新
                        if local_call.status != new_status or local_call.duration != duration:
                            local_call.status = new_status
                            local_call.duration = duration
                            local_call.save()
                            updated_count += 1
                        break
        
        # 2. 处理超时的"通话中"记录
        timeout_threshold = timezone.now() - datetime.timedelta(minutes=1)  # 1分钟超时，快速更新
        
        timed_out_calls = CallRecord.objects.filter(
            create_user=request.user,
            status=3,  # 3表示通话中
            call_time__lt=timeout_threshold
        )
        
        for call in timed_out_calls:
            # 超时的通话中记录标记为已通话（假设通话已完成）
            call.status = 1  # 1表示已通话
            # 设置合理的通话时长，默认为60秒
            if call.duration == 0:
                call.duration = 60
            call.save()
            updated_count += 1
        
        return JsonResponse({'code': 0, 'msg': f'成功更新{updated_count}条通话状态', 'updated_count': updated_count})
    except requests.exceptions.ConnectionError:
        message = _sip_connection_error_message(lycc_url or _get_sip_server_url())
        logger.error(f'更新通话状态失败: {message}')
        return JsonResponse({'code': 1, 'msg': message})
    except requests.exceptions.Timeout:
        message = f'SIP服务器请求超时：{lycc_url or _get_sip_server_url()} 响应超时，请检查服务状态和网络链路。'
        logger.error(f'更新通话状态失败: {message}')
        return JsonResponse({'code': 1, 'msg': message})
    except Exception as e:
        logger.error(f'更新通话状态失败: {str(e)}')
        return JsonResponse({'code': 1, 'msg': f'更新通话状态失败: {str(e)}'})

