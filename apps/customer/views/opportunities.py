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



class OpportunityListView(LoginRequiredMixin, ListView):
    """机会线索列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = Customer
    template_name = 'customer/opportunity_list.html'
    context_object_name = 'opportunities'

    def get_queryset(self):
        # 机会线索：意向状态为高意向的客户
        return customer_scope(self.request.user).filter(intent_status__in=[1, 2, 3])

class OpportunityListDataView(LoginRequiredMixin, View):
    """机会线索列表数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        try:
            queryset = customer_scope(request.user).filter(intent_status__in=[1, 2, 3])
            
            # 处理搜索
            search = request.GET.get('search', '')
            if search:
                queryset = queryset.filter(name__icontains=search)
            
            # 分页
            page = int(request.GET.get('page', 1))
            limit = CommonService.get_page_size(request, 20)
            start = (page - 1) * limit
            end = start + limit
            
            total_count = queryset.count()
            paginated_queryset = queryset[start:end]
            
            data = []
            for customer in paginated_queryset:
                data.append({
                    'id': customer.id,
                    'name': customer.name,
                    'province': customer.province,
                    'city': customer.city,
                    'intent_status': customer.intent_status,
                    'follow_time': customer.get_follow_time_display(),
                    'next_time': customer.get_next_time_display(),
                    'create_time': customer.create_time.strftime('%Y-%m-%d %H:%M:%S')
                })
            
            return JsonResponse({
                'code': 0,
                'msg': '',
                'count': total_count,
                'data': data
            })
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'获取失败: {str(e)}'})

# 跟进记录管理视图
