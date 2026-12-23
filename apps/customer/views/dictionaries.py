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

from .custom_fields import _field_management_url, _is_embedded_field_management_request


@login_required
def customer_source_list(request):
    if not _is_embedded_field_management_request(request):
        return redirect(_field_management_url('customer-source'))
    return generic_list_view(
        request,
        CustomerSource,
        'customer/customer_source_list.html',
        search_fields=['title']
    )


@login_required
def customer_source_form(request, pk=None):
    return generic_form_view(
        request,
        CustomerSource,
        CustomerSourceForm,
        'customer/customer_source_form.html',
        'customer:customer_source_list',
        pk
    )


@login_required
def customer_source_list_data(request):
    try:
        search = request.GET.get('search', '')
        page = int(request.GET.get('page', 1))
        limit = CommonService.get_page_size(request, 20)
        
        queryset = CustomerSource.objects.filter(delete_time=0)
        
        if search:
            queryset = queryset.filter(title__icontains=search)
        
        queryset = queryset.order_by('sort', 'id')
        
        paginator = Paginator(queryset, limit)
        page_obj = paginator.get_page(page)
        
        data = []
        for obj in page_obj:
            data.append({
                'id': obj.id,
                'title': obj.title,
                'sort': obj.sort,
                'status': obj.status,
                'status_display': '启用' if obj.status == 1 else '禁用',
                'create_time': obj.create_time.strftime('%Y-%m-%d %H:%M:%S') if obj.create_time else ''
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
def customer_source_toggle(request, pk):
    try:
        obj = get_object_or_404(CustomerSource, pk=pk, delete_time=0)
        obj.status = 1 - obj.status
        obj.save()
        
        status_text = '启用' if obj.status == 1 else '禁用'
        return JsonResponse({'code': 0, 'msg': f'客户来源已{status_text}'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})


@login_required
def customer_source_delete(request, pk):
    try:
        obj = get_object_or_404(CustomerSource, pk=pk, delete_time=0)
        obj.delete_time = int(timezone.now().timestamp())
        obj.save()
        
        return JsonResponse({'code': 0, 'msg': '删除成功'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


@login_required
def customer_grade_list(request):
    if not _is_embedded_field_management_request(request):
        return redirect(_field_management_url('customer-grade'))
    return generic_list_view(
        request,
        CustomerGrade,
        'customer/customer_grade_list.html',
        search_fields=['title']
    )


@login_required
def customer_grade_form(request, pk=None):
    return generic_form_view(
        request,
        CustomerGrade,
        CustomerGradeForm,
        'customer/customer_grade_form.html',
        'customer:customer_grade_list',
        pk
    )


@login_required
def customer_grade_list_data(request):
    try:
        search = request.GET.get('search', '')
        page = int(request.GET.get('page', 1))
        limit = CommonService.get_page_size(request, 20)
        
        queryset = CustomerGrade.objects.filter(delete_time=0)
        
        if search:
            queryset = queryset.filter(title__icontains=search)
        
        queryset = queryset.order_by('sort', 'id')
        
        paginator = Paginator(queryset, limit)
        page_obj = paginator.get_page(page)
        
        data = []
        for obj in page_obj:
            data.append({
                'id': obj.id,
                'title': obj.title,
                'sort': obj.sort,
                'status': obj.status,
                'status_display': '启用' if obj.status == 1 else '禁用',
                'create_time': obj.create_time.strftime('%Y-%m-%d %H:%M:%S') if obj.create_time else ''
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
def customer_grade_toggle(request, pk):
    try:
        obj = get_object_or_404(CustomerGrade, pk=pk, delete_time=0)
        obj.status = 1 - obj.status
        obj.save()
        
        status_text = '启用' if obj.status == 1 else '禁用'
        return JsonResponse({'code': 0, 'msg': f'客户等级已{status_text}'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})


@login_required
def customer_grade_delete(request, pk):
    try:
        obj = get_object_or_404(CustomerGrade, pk=pk, delete_time=0)
        obj.delete_time = int(timezone.now().timestamp())
        obj.save()
        
        return JsonResponse({'code': 0, 'msg': '删除成功'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


@login_required
def customer_intent_list(request):
    if not _is_embedded_field_management_request(request):
        return redirect(_field_management_url('customer-intent'))
    return generic_list_view(
        request,
        CustomerIntent,
        'customer/customer_intent_list.html',
        search_fields=['name']
    )


@login_required
def customer_intent_form(request, pk=None):
    return generic_form_view(
        request,
        CustomerIntent,
        CustomerIntentForm,
        'customer/customer_intent_form.html',
        'customer:customer_intent_list',
        pk
    )


@login_required
def customer_intent_list_data(request):
    try:
        search = request.GET.get('search', '')
        page = int(request.GET.get('page', 1))
        limit = CommonService.get_page_size(request, 20)
        
        queryset = CustomerIntent.objects.filter(delete_time=0)
        
        if search:
            queryset = queryset.filter(name__icontains=search)
        
        queryset = queryset.order_by('sort', 'id')
        
        paginator = Paginator(queryset, limit)
        page_obj = paginator.get_page(page)
        
        data = []
        for obj in page_obj:
            data.append({
                'id': obj.id,
                'name': obj.name,
                'sort': obj.sort,
                'status': obj.status,
                'status_display': '启用' if obj.status == 1 else '禁用',
                'create_time': obj.create_time.strftime('%Y-%m-%d %H:%M:%S') if obj.create_time else ''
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
def customer_intent_toggle(request, pk):
    try:
        obj = get_object_or_404(CustomerIntent, pk=pk, delete_time=0)
        obj.status = 1 - obj.status
        obj.save()
        
        status_text = '启用' if obj.status == 1 else '禁用'
        return JsonResponse({'code': 0, 'msg': f'客户意向已{status_text}'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})


@login_required
def customer_intent_delete(request, pk):
    try:
        obj = get_object_or_404(CustomerIntent, pk=pk, delete_time=0)
        obj.delete_time = int(timezone.now().timestamp())
        obj.save()
        
        return JsonResponse({'code': 0, 'msg': '删除成功'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


@login_required
def customer_intent_update_sort(request, pk):
    try:
        obj = get_object_or_404(CustomerIntent, pk=pk, delete_time=0)
        new_sort = int(request.POST.get('sort', 0))
        
        obj.sort = new_sort
        obj.save()
        
        return JsonResponse({'code': 0, 'msg': '排序更新成功'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'排序更新失败: {str(e)}'})


@login_required
def customer_intent_batch_update_sort(request):
    try:
        data = json.loads(request.body)
        intents = data.get('intents', [])
        
        for item in intents:
            intent_id = item.get('id')
            new_sort = item.get('sort')
            
            if intent_id and new_sort is not None:
                CustomerIntent.objects.filter(id=intent_id, delete_time=0).update(sort=new_sort)
        
        return JsonResponse({'code': 0, 'msg': '批量排序更新成功'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'批量排序更新失败: {str(e)}'})


