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


@login_required
def get_employee_list(request):
    """
    获取员工列表，用于客户共享选择
    """
    try:
        # 获取所有员工
        from apps.user.models import Admin
        employees = Admin.objects.filter(status=1).values('id', 'username', 'name')
        return JsonResponse(list(employees), safe=False)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

# 获取已共享员工视图
@login_required
def get_shared_employees(request, customer_id):
    """
    获取指定客户已共享的员工ID列表
    """
    try:
        customer = get_scoped_customer(request.user, id=customer_id)
        # 解析share_ids字段，获取已共享的员工ID列表
        return JsonResponse(sorted(exact_legacy_share_ids(customer.share_ids)), safe=False)
    except Customer.DoesNotExist:
        return JsonResponse([], safe=False)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

# 设置客户共享视图
@login_required
def set_customer_share(request, customer_id):
    """
    设置客户共享给指定员工
    """
    try:
        # 获取当前用户
        user = request.user
        # 获取客户对象
        customer = get_scoped_customer(user, id=customer_id)
        
        # 检查权限：只有客户归属人可以设置共享
        if customer.belong_uid != user.id and not (hasattr(user, 'is_superuser') and user.is_superuser):
            return JsonResponse({'status': 'error', 'msg': '您没有权限设置此客户的共享'}, status=403)
        
        # 获取要共享的员工ID列表
        shared_user_ids = request.POST.getlist('user_ids[]', [])
        # 过滤并转换为整数
        shared_user_ids = [int(id) for id in shared_user_ids if id.isdigit()]
        
        # 转换为逗号分隔的字符串
        share_ids_str = ','.join(map(str, shared_user_ids))
        
        # 更新客户的共享字段
        customer.share_ids = share_ids_str
        customer.save()
        
        # 添加操作日志
        SystemLog.objects.create(
            user=request.user,
            log_type='update',
            module='客户管理',
            action='设置客户共享',
            content=f'将客户 "{customer.name}" 共享给员工ID: {share_ids_str}',
            ip_address=request.META.get('REMOTE_ADDR'),
            user_agent=request.META.get('HTTP_USER_AGENT')
        )
        
        return JsonResponse({'status': 'success', 'msg': '客户共享设置成功'})
    except Customer.DoesNotExist:
        return JsonResponse({'status': 'error', 'msg': '客户不存在'}, status=404)
    except Exception as e:
        logger.error(f"设置客户共享失败: {str(e)}")
        return JsonResponse({'status': 'error', 'msg': f'操作失败: {str(e)}'}, status=500)

# 公海客户认领视图
