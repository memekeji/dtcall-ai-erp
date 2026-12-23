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


class ContractAddView(LoginRequiredMixin, View):
    """合同添加页面视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        """渲染合同添加表单页面"""
        customer_id = request.GET.get('customer_id')
        
        # 生成默认合同编号（日期+序号格式）
        from django.utils import timezone
        date_str = timezone.now().strftime('%Y%m%d')
        
        # 查找当日已存在的最大序号
        last_contract = CustomerContract.objects.filter(
            contract_number__startswith=date_str
        ).order_by('-contract_number').first()
        
        if last_contract and last_contract.contract_number:
            try:
                if len(last_contract.contract_number) >= 12:
                    last_num = int(last_contract.contract_number[8:12])
                    new_num = last_num + 1
                else:
                    new_num = 1
            except (ValueError, IndexError):
                new_num = 1
        else:
            new_num = 1
        
        default_contract_number = f'{date_str}{new_num:04d}'
        
        # 加载合同分类数据
        try:
            from apps.contract.models import ContractCategory
            contract_categories = ContractCategory.objects.all()
            if hasattr(ContractCategory, 'is_active'):
                contract_categories = contract_categories.filter(is_active=True)
            contract_categories = contract_categories.order_by('name')
        except ImportError:
            contract_categories = []

        context = {
            'default_contract_number': default_contract_number,
            'contract_categories': contract_categories,
            'status_choices': CustomerContract.STATUS_CHOICES,
            'type_choices': CustomerContract.TYPE_CHOICES,
        }
        
        if customer_id:
            try:
                customer = get_scoped_customer(request.user, id=customer_id)
                context['customer'] = customer
                return render(request, 'customer/add_contract.html', context)
            except Customer.DoesNotExist:
                context['error'] = '客户不存在'
                return render(request, 'customer/add_contract.html', context)
        
        return render(request, 'customer/add_contract.html', context)

    def post(self, request):
        """处理合同添加表单提交"""
        from django.http import JsonResponse
        import json
        
        try:
            if request.content_type and 'application/json' in request.content_type:
                data = json.loads(request.body or '{}')
            else:
                data = request.POST.dict()
            
            # 获取客户ID
            customer_id = data.get('customer_id')
            if not customer_id:
                return JsonResponse({
                    'code': 1,
                    'msg': '客户ID不能为空'
                })
            
            # 验证客户是否存在
            try:
                customer = get_scoped_customer(request.user, id=customer_id)
            except Customer.DoesNotExist:
                return JsonResponse({
                    'code': 1,
                    'msg': '客户不存在'
                })
            
            # 验证必填字段
            required_fields = ['contract_number', 'name', 'amount', 'sign_date', 'status', 'category_id']
            for field in required_fields:
                if not data.get(field):
                    return JsonResponse({
                        'code': 1,
                        'msg': f'{field}字段不能为空'
                    })
            
            # 验证和转换日期格式
            from django.utils import timezone
            
            # 处理签订日期
            sign_date = None
            if data['sign_date']:
                try:
                    # 尝试解析日期格式
                    if isinstance(data['sign_date'], str):
                        # 如果是字符串，尝试解析为日期对象
                        sign_date = timezone.datetime.strptime(data['sign_date'], '%Y-%m-%d').date()
                    else:
                        # 如果不是字符串，直接使用
                        sign_date = data['sign_date']
                except (ValueError, TypeError):
                    return JsonResponse({
                        'code': 1,
                        'msg': '签订日期格式错误，应为YYYY-MM-DD格式'
                    })
            
            # 处理到期日期
            end_date = None
            if data.get('end_date'):
                try:
                    if isinstance(data['end_date'], str):
                        end_date = timezone.datetime.strptime(data['end_date'], '%Y-%m-%d').date()
                    else:
                        end_date = data['end_date']
                except (ValueError, TypeError):
                    return JsonResponse({
                        'code': 1,
                        'msg': '到期日期格式错误，应为YYYY-MM-DD格式'
                    })
            
            # 创建合同记录
            contract = CustomerContract.objects.create(
                customer=customer,
                contract_number=data['contract_number'],
                name=data['name'],
                amount=data['amount'],
                sign_date=sign_date,
                end_date=end_date,
                status=data['status'],
                category_id=data['category_id'],
                contract_type=data.get('contract_type', ''),
                description=data.get('description', ''),
                remark=data.get('remark', ''),
                create_user=request.user
            )
            
            # 返回成功响应
            return JsonResponse({
                'code': 0,
                'msg': '合同添加成功',
                'data': {
                    'id': contract.id,
                    'contract_number': contract.contract_number,
                    'name': contract.name
                }
            })
            
        except json.JSONDecodeError:
            return JsonResponse({
                'code': 1,
                'msg': '请求数据格式错误'
            })
        except Exception as e:
            logger.error(f"合同添加失败: {str(e)}")
            return JsonResponse({
                'code': 1,
                'msg': f'合同添加失败: {str(e)}'
            })


class ContractNumberCheckView(LoginRequiredMixin, View):
    """检查合同编号是否已存在"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        """检查合同编号是否已存在"""
        contract_number = request.POST.get('contract_number')
        
        if not contract_number:
            return JsonResponse({
                'exists': False,
                'msg': '合同编号不能为空'
            })
        
        # 检查编号是否已存在
        exists = CustomerContract.objects.filter(
            contract_number=contract_number
        ).exists()
        
        return JsonResponse({
            'exists': exists,
            'msg': '编号已存在' if exists else '编号可用'
        })


class ContractNumberGenerateView(LoginRequiredMixin, View):
    """生成新的合同编号"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        """生成新的合同编号"""
        from django.utils import timezone
        
        # 生成默认合同编号（日期+序号格式）
        date_str = timezone.now().strftime('%Y%m%d')
        
        # 查找当日已存在的最大序号
        last_contract = CustomerContract.objects.filter(
            contract_number__startswith=date_str
        ).order_by('-contract_number').first()
        
        if last_contract and last_contract.contract_number:
            try:
                if len(last_contract.contract_number) >= 12:
                    last_num = int(last_contract.contract_number[8:12])
                    new_num = last_num + 1
                else:
                    new_num = 1
            except (ValueError, IndexError):
                new_num = 1
        else:
            new_num = 1
        
        contract_number = f'{date_str}{new_num:04d}'
        
        return JsonResponse({
            'code': 0,
            'contract_number': contract_number,
            'msg': '合同编号生成成功'
        })


class CustomerContractListView(LoginRequiredMixin, View):
    """客户合同列表视图（用于局部刷新）"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request, customer_id):
        """获取客户合同列表HTML片段"""
        try:
            # 获取客户信息
            customer = get_scoped_customer(request.user, id=customer_id)
            
            # 获取客户的最近合同（最多5个）
            contracts = customer.contracts.filter(delete_time=0).order_by('-create_time')[:5]
            
            # 渲染合同列表HTML片段
            return render(request, 'customer/_contract_list.html', {
                'customer': customer,
                'contracts': contracts
            })
            
        except Customer.DoesNotExist:
            return HttpResponse('<p style="text-align: center; color: #999; padding: 20px;">客户不存在</p>')
        except Exception as e:
            logger.error(f"获取客户合同列表失败: {str(e)}")
            return HttpResponse('<p style="text-align: center; color: #999; padding: 20px;">获取合同列表失败</p>')


from django.core.paginator import Paginator
from apps.common.views_utils import generic_list_view, generic_form_view


