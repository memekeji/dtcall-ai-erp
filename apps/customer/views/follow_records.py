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
from .custom_fields import _field_management_url, _is_embedded_field_management_request


class FollowRecordListView(LoginRequiredMixin, ListView):
    """跟进记录列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = FollowRecord
    template_name = 'customer/follow_record_list.html'
    context_object_name = 'records'

    def get_queryset(self):
        # 获取当前用户有权限查看的客户ID列表
        return FollowRecord.objects.filter(
            customer__in=customer_scope(self.request.user),
            delete_time=0,
        )

class FollowRecordListDataView(LoginRequiredMixin, View):
    """跟进记录列表数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        try:
            # 获取当前用户
            user = self.request.user
            
            records = FollowRecord.objects.filter(
                customer__in=customer_scope(request.user),
                delete_time=0,
            ).select_related('customer', 'follow_user').order_by('-follow_time')
            
            # 处理搜索
            search = request.GET.get('search', '')
            if search:
                records = records.filter(Q(customer__name__icontains=search) | Q(content__icontains=search))
            
            # 分页
            page = int(request.GET.get('page', 1))
            limit = CommonService.get_page_size(request, 20)
            start = (page - 1) * limit
            end = start + limit
            
            total_count = records.count()
            paginated_records = records[start:end]
            
            data = []
            for record in paginated_records:
                data.append({
                    'id': record.id,
                    'customer_name': record.customer.name,
                    'follow_type': record.follow_type,
                    'follow_type_display': record.get_follow_type_display(),
                    'content': record.content,
                    'follow_user': record.follow_user.username,
                    'follow_time': record.follow_time.strftime('%Y-%m-%d %H:%M:%S'),
                    'next_follow_time': record.next_follow_time.strftime('%Y-%m-%d %H:%M:%S') if record.next_follow_time else ''
                })
            
            return JsonResponse({
                'code': 0,
                'msg': '',
                'count': total_count,
                'data': data
            })
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'获取失败: {str(e)}'})

class FollowRecordCreateView(LoginRequiredMixin, View):
    """创建跟进记录视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def get(self, request):
        customer_id = request.GET.get('customer_id')
        if customer_id:
            try:
                # 获取当前用户
                user = request.user
                # 检查客户是否存在且当前用户有权限查看
                customer = get_scoped_customer(user, id=customer_id)
                        
                # 获取客户的联系人列表
                contacts = customer.contacts.all()
                # 获取所有启用的自定义跟进字段
                from apps.customer.models import FollowField
                follow_fields = FollowField.objects.filter(is_active=True).order_by('sort_order')
                
                return render(request, 'customer/follow_record_form.html', {
                    'customer': customer,
                    'contacts': contacts,
                    'follow_fields': follow_fields,
                    'existing_values': {}  # 添加跟进时没有现有值
                })
            except Customer.DoesNotExist:
                return JsonResponse({'status': 'error', 'message': '客户不存在'}, json_dumps_params={'ensure_ascii': False})
        return render(request, 'customer/follow_record_form.html', {
            'existing_values': {}  # 即使没有客户ID也传递空字典
        })
    
    def post(self, request):
        try:
            customer_id = request.POST.get('customer_id')
            follow_type = request.POST.get('follow_type')
            contact_id = request.POST.get('contact_id')  # 新增联系人选择
            content = request.POST.get('content')
            next_follow_time = request.POST.get('next_follow_time')
            
            # 检查必填字段是否为空
            missing_fields = []
            if not customer_id or customer_id.strip() == '':
                missing_fields.append('客户ID')
            if not follow_type or follow_type.strip() == '':
                missing_fields.append('跟进方式')
            if not content or content.strip() == '':
                missing_fields.append('跟进内容')
            
            if missing_fields:
                return JsonResponse({'status': 'error', 'message': f'以下字段不能为空: {", ".join(missing_fields)}'})
            
            # 获取当前用户
            user = request.user
            # 检查客户是否存在且当前用户有权限查看
            customer = get_scoped_customer(user, id=customer_id)
            
            # 创建跟进记录
            follow_record = FollowRecord.objects.create(
                customer=customer,
                follow_type=follow_type,
                content=content,
                follow_user=request.user,
                next_follow_time=next_follow_time if next_follow_time else None
            )
            
            # 如果选择了联系人，可以在内容中记录
            if contact_id:
                try:
                    contact = customer.contacts.get(id=contact_id)
                    follow_record.content = f"联系人：{contact.contact_person}({contact.phone})\n{content}"
                    follow_record.save()
                except:
                    pass
            
            # 保存自定义字段值
            from apps.customer.models import FollowField, FollowRecordCustomFieldValue
            follow_fields = FollowField.objects.filter(is_active=True)
            
            for field in follow_fields:
                field_value = request.POST.get(f'custom_field_{field.id}')
                if field_value is not None:
                    # 处理复选框类型
                    if field.field_type == 'checkbox':
                        selected_values = request.POST.getlist(f'custom_field_{field.id}')
                        field_value = ','.join(selected_values)
                    
                    # 保存或更新自定义字段值
                    FollowRecordCustomFieldValue.objects.update_or_create(
                        follow_record=follow_record,
                        field=field,
                        defaults={'value': field_value}
                    )
            
            # 更新客户的最新跟进时间
            customer.follow_time = int(timezone.now().timestamp())
            customer.save()
            
            return JsonResponse({'status': 'success', 'message': '跟进记录添加成功'}, json_dumps_params={'ensure_ascii': False})
            
        except Customer.DoesNotExist:
            return JsonResponse({'status': 'error', 'message': '客户不存在'}, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f"创建跟进记录失败: {str(e)}")
            return JsonResponse({'status': 'error', 'message': f'添加失败: {str(e)}'}, json_dumps_params={'ensure_ascii': False})

class FollowRecordUpdateView(LoginRequiredMixin, UpdateView):
    """编辑跟进记录视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = FollowRecord
    template_name = 'customer/follow_record_form.html'
    fields = ['customer', 'follow_type', 'content', 'next_follow_time']
    success_url = reverse_lazy('customer:follow_record_list')
    
    def get_context_data(self, **kwargs):
        """获取上下文数据，添加自定义跟进字段"""
        context = super().get_context_data(**kwargs)
        # 获取所有启用的自定义跟进字段
        from apps.customer.models import FollowField
        context['follow_fields'] = FollowField.objects.filter(is_active=True)
        
        # 获取现有的自定义字段值
        from apps.customer.models import FollowRecordCustomFieldValue
        record = self.object
        existing_values = {}
        if record:
            custom_values = FollowRecordCustomFieldValue.objects.filter(follow_record=record)
            for cv in custom_values:
                existing_values[cv.field_id] = cv.value
        context['existing_values'] = existing_values
        
        return context
    
    def post(self, request, *args, **kwargs):
        """处理表单提交，保存自定义字段值"""
        self.object = self.get_object()
        response = super().post(request, *args, **kwargs)
        
        if self.object:
            # 处理自定义字段值
            from apps.customer.models import FollowField, FollowRecordCustomFieldValue
            follow_fields = FollowField.objects.filter(is_active=True)
            
            # 删除旧的自定义字段值
            FollowRecordCustomFieldValue.objects.filter(follow_record=self.object).delete()
            
            # 保存新的自定义字段值
            for field in follow_fields:
                field_key = f'custom_field_{field.id}'
                
                # 处理复选框类型
                if field.field_type == 'checkbox':
                    # 获取所有选中的值
                    checkbox_values = request.POST.getlist(field_key)
                    if checkbox_values:
                        value = ','.join(checkbox_values)
                        FollowRecordCustomFieldValue.objects.create(
                            follow_record=self.object,
                            field_id=field.id,
                            value=value
                        )
                else:
                    # 处理其他类型
                    value = request.POST.get(field_key)
                    if value is not None and value.strip() != '':
                        FollowRecordCustomFieldValue.objects.create(
                            follow_record=self.object,
                            field_id=field.id,
                            value=value.strip()
                        )
        
        return response

# 拨号记录管理视图（简单实现）
@login_required
def follow_field_list_data(request):
    """跟进字段列表数据API"""
    from ..models import FollowField
    from django.core.paginator import Paginator
    from django.db.models import Q
    from django.http import JsonResponse
    
    try:
        search = request.GET.get('search', '')
        page = int(request.GET.get('page', 1))
        limit = CommonService.get_page_size(request, 20)
        
        # 构建查询
        query = Q()
        if search:
            query |= Q(name__icontains=search) | Q(field_name__icontains=search)
        
        # 获取数据
        fields = FollowField.objects.filter(query).order_by('sort_order', 'id')
        
        # 分页
        paginator = Paginator(fields, limit)
        page_obj = paginator.get_page(page)
        
        # 构建返回数据
        data = []
        for field in page_obj:
            data.append({
                'id': field.id,
                'name': field.name,
                'field_name': field.field_name,
                'field_type': field.field_type,
                'get_field_type_display': field.get_field_type_display(),
                'is_required': field.is_required,
                'sort_order': field.sort_order,
                'is_active': field.is_active,
                'created_at': field.created_at.strftime('%Y-%m-%d %H:%M:%S') if field.created_at else ''
            })
        
        return JsonResponse({
            'code': 0,
            'msg': '',
            'count': paginator.count,
            'data': data
        })
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'获取失败: {str(e)}'})

@login_required
def follow_field_toggle(request, pk):
    """切换跟进字段状态"""
    try:
        from ..models import FollowField
        field = FollowField.objects.get(id=pk)
        field.is_active = not field.is_active
        field.save()
        
        status_text = '启用' if field.is_active else '禁用'
        return JsonResponse({'code': 0, 'msg': f'字段已{status_text}'})
        
    except FollowField.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '字段不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})

@login_required
def follow_field_delete(request, pk):
    """删除跟进字段"""
    try:
        from ..models import FollowField
        field = FollowField.objects.get(id=pk)
        field.delete()
        
        return JsonResponse({'code': 0, 'msg': '删除成功'})
        
    except FollowField.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '字段不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})

# 订单字段管理视图
@login_required
def follow_field_sync(request):
    """同步跟进字段配置"""
    from django.http import JsonResponse
    from ..models import FollowField, FollowRecord, FollowRecordCustomFieldValue
    
    if request.method == 'POST':
        try:
            # 获取所有启用的跟进字段
            active_fields = FollowField.objects.filter(is_active=True)
            
            # 获取所有跟进记录
            follow_records = FollowRecord.objects.all()
            
            # 为每个跟进记录同步字段
            sync_count = 0
            for follow_record in follow_records:
                for field in active_fields:
                    # 检查是否已存在对应的自定义字段值记录
                    custom_field_value, created = FollowRecordCustomFieldValue.objects.get_or_create(
                        follow_record=follow_record,
                        field=field,
                        defaults={'value': ''}
                    )
                    if created:
                        sync_count += 1

            # 返回成功响应
            return JsonResponse({
                'status': 'success',
                'message': f'成功同步 {sync_count} 个跟进字段配置'
            })
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': f'同步失败: {str(e)}'
            })
    else:
        return JsonResponse({
            'status': 'error',
            'message': '无效的请求方法'
        })


@login_required
def follow_field_list(request):
    if not _is_embedded_field_management_request(request):
        return redirect(_field_management_url('follow-field'))
    return generic_list_view(
        request,
        FollowField,
        'customer/follow_field_list.html',
        search_fields=['name', 'field_name'],
        list_url=reverse_lazy('customer:follow_field_list_data'),
        add_url=reverse_lazy('customer:follow_field_form'),
        edit_url='/customer/follow/field/form/{id}/',
        delete_url='/customer/follow/field/delete/{id}/',
    )


@login_required
def follow_field_form(request, pk=None):
    return generic_form_view(
        request,
        FollowField,
        FollowFieldForm,
        'customer/follow_field_form.html',
        'customer:follow_field_list',
        pk
    )


