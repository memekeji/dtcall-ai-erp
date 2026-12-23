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


CUSTOMER_FORMULA_TOKEN_PATTERN = re.compile(r'\{([a-zA-Z0-9_]+)\}')
CUSTOMER_LIST_COLUMN_CONFIG_KEY_TEMPLATE = 'customer_list_columns_user_{user_id}'
CUSTOMER_SAFE_FORMULA_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
CUSTOMER_SAFE_UNARY_OPERATORS = {
    ast.UAdd: lambda value: value,
    ast.USub: lambda value: -value,
}
CUSTOMER_INDUSTRY_KEYWORDS = (
    (1, ("互联网", "软件", "信息技术", "数据服务", "云计算", "人工智能", "网络科技")),
    (2, ("金融", "银行", "证券", "保险", "基金", "投资管理")),
    (3, ("制造", "生产", "工业", "装备", "电子制造", "机械")),
    (4, ("零售", "商贸", "销售", "电商", "电子商务")),
    (5, ("医疗", "医药", "生物科技", "健康")),
    (6, ("教育", "培训", "学校")),
    (7, ("房地产", "物业", "置业")),
    (8, ("物流", "运输", "供应链", "仓储")),
    (9, ("餐饮", "食品服务")),
    (10, ("旅游", "旅行", "酒店")),
    (11, ("能源", "电力", "新能源", "石油", "煤炭")),
    (12, ("农业", "林业", "畜牧", "渔业")),
    (13, ("媒体", "传媒", "出版", "广告")),
    (14, ("娱乐", "文化", "影视", "游戏")),
    (15, ("体育", "健身")),
    (16, ("汽车", "车辆")),
    (17, ("建筑", "工程", "施工", "装饰")),
    (18, ("法律", "律师")),
    (19, ("咨询", "企业管理")),
    (20, ("服务业", "商务服务", "居民服务")),
)
MUNICIPALITIES = ("北京市", "上海市", "天津市", "重庆市")


def _get_customer_field_options(field):
    if not field.options:
        return []
    return [option.strip() for option in field.options.replace(',', '\n').split('\n') if option.strip()]


def _parse_customer_list_field_value(value):
    if not value:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]

    text = str(value).strip()
    if not text:
        return []

    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        parsed = None

    if isinstance(parsed, list):
        return [str(item).strip() for item in parsed if str(item).strip()]

    return [item.strip() for item in text.replace(',', '\n').split('\n') if item.strip()]


def _serialize_customer_list_field_value(values):
    cleaned_values = [str(value).strip() for value in values if str(value).strip()]
    return json.dumps(cleaned_values, ensure_ascii=False)


def _parse_customer_related_field_value(value):
    if not value:
        return []

    if isinstance(value, list):
        return [
            {
                'source': str(item.get('source', '')).strip(),
                'value': str(item.get('value', '')).strip(),
            }
            for item in value
            if isinstance(item, dict) and str(item.get('source', '')).strip()
        ]

    try:
        parsed = json.loads(str(value))
    except (TypeError, ValueError):
        return []

    if not isinstance(parsed, list):
        return []

    normalized_items = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        source = str(item.get('source', '')).strip()
        if not source:
            continue
        normalized_items.append({
            'source': source,
            'value': str(item.get('value', '')).strip(),
        })
    return normalized_items


def _serialize_customer_related_field_value(source_values, related_values):
    normalized_items = []
    for index, source_value in enumerate(source_values):
        source_text = str(source_value).strip()
        if not source_text:
            continue
        related_text = ''
        if index < len(related_values):
            related_text = str(related_values[index]).strip()
        normalized_items.append({
            'source': source_text,
            'value': related_text,
        })
    return json.dumps(normalized_items, ensure_ascii=False)


def _format_customer_decimal_value(value):
    normalized = value.normalize()
    text = format(normalized, 'f')
    if '.' in text:
        text = text.rstrip('0').rstrip('.')
    return text or '0'


def _get_customer_request_field_values(request, field):
    field_key = f'custom_field_{field.id}'
    if field.field_type == 'checkbox':
        return ['1' if request.POST.get(field_key) else '0']
    if field.field_type == 'list':
        return [str(item).strip() for item in request.POST.getlist(field_key) if str(item).strip()]
    value = str(request.POST.get(field_key, '')).strip()
    return [value] if value else []


def _get_customer_request_field_value_map(request):
    value_map = {}
    custom_fields = CustomerField.objects.filter(delete_time=0)
    for field in custom_fields:
        values = _get_customer_request_field_values(request, field)
        value_map[field.field_name] = values
    return value_map


def _get_customer_list_column_config_key(user_id):
    return CUSTOMER_LIST_COLUMN_CONFIG_KEY_TEMPLATE.format(user_id=user_id)


def _build_customer_list_column_options(custom_fields, is_superuser=False):
    options = [
        {'key': 'id', 'title': 'ID', 'default': True, 'locked': True},
        {'key': 'name', 'title': '客户名称', 'default': True, 'locked': True},
        {'key': 'contact_name', 'title': '联系人', 'default': True, 'locked': False},
        {'key': 'phone', 'title': '联系电话', 'default': True, 'locked': False},
        {'key': 'email', 'title': '邮箱', 'default': True, 'locked': False},
        {'key': 'customer_source', 'title': '客户来源', 'default': True, 'locked': False},
        {'key': 'customer_grade', 'title': '客户等级', 'default': True, 'locked': False},
        {'key': 'customer_intent', 'title': '客户意向', 'default': True, 'locked': False},
        {'key': 'address', 'title': '地址', 'default': True, 'locked': False},
        {'key': 'create_time', 'title': '创建时间', 'default': True, 'locked': False},
    ]
    if is_superuser:
        options.append({'key': 'customer_owner', 'title': '客户归属', 'default': True, 'locked': False})

    for field in custom_fields:
        options.append({
            'key': f'custom_{field.id}',
            'title': field.name,
            'default': True,
            'locked': False,
            'field_id': field.id,
            'is_custom': True,
        })
    return options


def _get_customer_list_column_settings(user, custom_fields, is_superuser=False):
    options = _build_customer_list_column_options(custom_fields, is_superuser=is_superuser)
    default_keys = [item['key'] for item in options if item.get('default')]
    config_key = _get_customer_list_column_config_key(user.id)
    saved_value = SystemConfiguration.objects.filter(
        key=config_key,
        is_active=True,
    ).values_list('value', flat=True).first()

    visible_keys = list(default_keys)
    if saved_value:
        try:
            parsed_value = json.loads(saved_value)
        except (TypeError, ValueError):
            parsed_value = None

        allowed_keys = {item['key'] for item in options}
        known_keys = None
        if isinstance(parsed_value, list):
            visible_keys = [key for key in parsed_value if key in allowed_keys]
        elif isinstance(parsed_value, dict):
            stored_visible_keys = parsed_value.get('visible_keys', [])
            stored_known_keys = parsed_value.get('known_keys', [])
            if isinstance(stored_visible_keys, list):
                visible_keys = [key for key in stored_visible_keys if key in allowed_keys]
            if isinstance(stored_known_keys, list):
                known_keys = {key for key in stored_known_keys if isinstance(key, str)}

        if known_keys is None:
            # 旧配置只保存可见列，无法判断缺失的自定义列是否被用户主动隐藏。
            # 将后来新增的列表字段默认补入，下一次保存后会升级为可区分隐藏状态的新格式。
            newly_added_default_keys = [
                item['key'] for item in options
                if item.get('is_custom') and item.get('default') and item['key'] not in visible_keys
            ]
        else:
            newly_added_default_keys = [
                key for key in default_keys
                if key not in known_keys and key not in visible_keys
            ]

        visible_keys.extend(newly_added_default_keys)

    locked_keys = [item['key'] for item in options if item.get('locked')]
    for key in locked_keys:
        if key not in visible_keys:
            visible_keys.insert(0, key)

    return {
        'options': options,
        'visible_keys': visible_keys,
    }


@login_required
@require_POST
def save_customer_list_column_settings(request):
    try:
        custom_fields = list(CustomerField.objects.filter(
            status=True,
            delete_time=0,
            is_list_display=True,
        ).order_by('sort', 'id'))
        is_superuser = hasattr(request.user, 'is_superuser') and request.user.is_superuser
        column_settings = _get_customer_list_column_settings(
            request.user,
            custom_fields,
            is_superuser=is_superuser,
        )
        allowed_keys = {item['key'] for item in column_settings['options']}
        locked_keys = {item['key'] for item in column_settings['options'] if item.get('locked')}

        raw_keys = request.POST.get('visible_columns', '[]')
        visible_keys = json.loads(raw_keys)
        if not isinstance(visible_keys, list):
            raise ValueError('visible_columns 格式不正确')

        normalized_keys = []
        for key in visible_keys:
            key_text = str(key).strip()
            if key_text and key_text in allowed_keys and key_text not in normalized_keys:
                normalized_keys.append(key_text)

        for key in locked_keys:
            if key not in normalized_keys:
                normalized_keys.insert(0, key)

        SystemConfiguration.objects.update_or_create(
            key=_get_customer_list_column_config_key(request.user.id),
            defaults={
                'value': json.dumps({
                    'visible_keys': normalized_keys,
                    'known_keys': sorted(allowed_keys),
                }, ensure_ascii=False),
                'description': f'客户列表列显示配置(User:{request.user.id})',
                'is_active': True,
            }
        )
        return JsonResponse({'code': 0, 'msg': '列表列设置已保存'})
    except Exception as e:
        logger.error(f'保存客户列表列设置失败: {str(e)}', exc_info=True)
        return JsonResponse({'code': 1, 'msg': f'保存失败: {str(e)}'})


def _get_customer_formula_tokens(expression):
    return CUSTOMER_FORMULA_TOKEN_PATTERN.findall(expression or '')


def _safe_customer_decimal_eval(expression):
    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return Decimal(str(node.value))
            raise ValueError('unsupported constant')
        if isinstance(node, ast.Num):
            return Decimal(str(node.n))
        if isinstance(node, ast.BinOp) and type(node.op) in CUSTOMER_SAFE_FORMULA_OPERATORS:
            left = _eval(node.left)
            right = _eval(node.right)
            if type(node.op) is ast.Div and right == 0:
                return Decimal('0')
            return CUSTOMER_SAFE_FORMULA_OPERATORS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in CUSTOMER_SAFE_UNARY_OPERATORS:
            return CUSTOMER_SAFE_UNARY_OPERATORS[type(node.op)](_eval(node.operand))
        raise ValueError('unsupported expression')

    parsed = ast.parse(expression, mode='eval')
    return _eval(parsed)


def _calculate_customer_formula_value(field, request):
    expression = (getattr(field, 'formula_expression', '') or '').strip()
    if not expression:
        return ''

    value_map = _get_customer_request_field_value_map(request)
    tokens = _get_customer_formula_tokens(expression)
    if not tokens:
        return ''

    token_values = {}
    for token in tokens:
        values = value_map.get(token, [])
        if not values:
            token_values[token] = Decimal('0')
            continue
        try:
            token_values[token] = Decimal(str(values[0]))
        except (InvalidOperation, TypeError, ValueError):
            token_values[token] = Decimal('0')

    normalized_expression = expression
    for token in sorted(set(tokens), key=len, reverse=True):
        normalized_expression = normalized_expression.replace(
            f'{{{token}}}',
            str(token_values[token]),
        )

    try:
        result = _safe_customer_decimal_eval(normalized_expression)
    except (SyntaxError, ValueError, InvalidOperation, ZeroDivisionError):
        return ''
    return _format_customer_decimal_value(result)


def _calculate_customer_related_value(field, request):
    if getattr(field, 'calculation_type', '') == 'formula':
        return _calculate_customer_formula_value(field, request)

    related_field = getattr(field, 'related_field', None)
    if not related_field:
        return ''

    source_values = _get_customer_request_field_values(request, related_field)
    calculation_type = getattr(field, 'calculation_type', '') or 'count'

    if calculation_type == 'count':
        return str(len(source_values))

    if calculation_type == 'concat':
        return '、'.join(source_values)

    numeric_values = []
    for item in source_values:
        try:
            numeric_values.append(Decimal(str(item)))
        except (InvalidOperation, TypeError, ValueError):
            continue

    if not numeric_values:
        return ''

    if calculation_type == 'sum':
        return _format_customer_decimal_value(sum(numeric_values, Decimal('0')))
    if calculation_type == 'avg':
        average = sum(numeric_values, Decimal('0')) / Decimal(len(numeric_values))
        return _format_customer_decimal_value(average)
    if calculation_type == 'max':
        return _format_customer_decimal_value(max(numeric_values))
    if calculation_type == 'min':
        return _format_customer_decimal_value(min(numeric_values))
    return ''


def _is_checked_post_flag(request, field_name):
    value = str(request.POST.get(field_name, '')).strip().lower()
    return value in {'1', 'true', 'on', 'yes'}


def _get_selected_auto_create_targets(request, *targets):
    return {
        target for target in targets
        if _is_checked_post_flag(request, f'auto_create_{target}')
    }


def _get_customer_bound_child_fields(fields):
    bound_children = {}
    for field in fields:
        if not getattr(field, 'relation_enabled', False):
            continue
        if getattr(field, 'relation_type', '') != 'bind':
            continue
        if not getattr(field, 'related_field_id', None):
            continue
        bound_children.setdefault(field.related_field_id, []).append(field)
    for child_fields in bound_children.values():
        child_fields.sort(key=lambda item: (item.sort, item.id))
    return bound_children


def _build_customer_related_rows(field, current_values):
    current_values = current_values or {}
    primary_items = _parse_customer_list_field_value(current_values.get(field.id, ''))
    child_value_map = {
        child.id: _parse_customer_related_field_value(current_values.get(child.id, ''))
        for child in getattr(field, 'bound_children', [])
    }

    row_count = len(primary_items)
    if row_count == 0:
        row_count = 1

    rows = []
    for index in range(row_count):
        row = {
            'primary_value': primary_items[index] if index < len(primary_items) else '',
            'children': [],
        }
        for child in getattr(field, 'bound_children', []):
            child_items = child_value_map.get(child.id, [])
            child_value = ''
            if index < len(child_items):
                child_value = child_items[index].get('value', '')
            row['children'].append({
                'id': child.id,
                'name': child.name,
                'field_name': child.field_name,
                'value': child_value,
                'required': child.is_required,
            })
        rows.append(row)
    return rows


def _display_customer_custom_field_value(field, value):
    if field.field_type == 'checkbox':
        return '是' if value == '1' else '否'
    if getattr(field, 'relation_enabled', False) and getattr(field, 'relation_type', '') == 'bind':
        return '、'.join(
            item.get('value', '')
            for item in _parse_customer_related_field_value(value)
            if item.get('value', '')
        )
    if getattr(field, 'relation_enabled', False) and getattr(field, 'relation_type', '') == 'calculate':
        if getattr(field, 'calculation_type', '') == 'concat':
            return value or ''
        return value or ''
    if field.field_type == 'list':
        return '、'.join(_parse_customer_list_field_value(value))
    return value or ''


def _prepare_customer_custom_fields(custom_fields, current_values=None):
    current_values = current_values or {}
    field_list = list(custom_fields)
    bound_children = _get_customer_bound_child_fields(field_list)
    prepared_fields = []

    for field in field_list:
        field.options_list = _get_customer_field_options(field)
        field.current_value = current_values.get(field.id, '')
        field.current_items = _parse_customer_list_field_value(field.current_value)
        field.bound_children = bound_children.get(field.id, [])
        field.related_rows = _build_customer_related_rows(field, current_values) if field.bound_children else []
        field.formula_expression = getattr(field, 'formula_expression', '') or ''
        field.formula_tokens = _get_customer_formula_tokens(field.formula_expression)
        field.is_calculated = bool(
            getattr(field, 'relation_enabled', False) and
            getattr(field, 'relation_type', '') == 'calculate' and (
                getattr(field, 'related_field_id', None) or field.formula_expression
            )
        )
        field.is_bound_child = bool(
            getattr(field, 'relation_enabled', False) and
            getattr(field, 'relation_type', '') == 'bind' and
            getattr(field, 'related_field_id', None)
        )
        if field.is_bound_child:
            continue
        prepared_fields.append(field)
    return prepared_fields


def _get_customer_custom_field_post_value(request, field):
    field_key = f'custom_field_{field.id}'
    if field.field_type == 'checkbox':
        return '1' if request.POST.get(field_key) else '0'
    if getattr(field, 'relation_enabled', False) and getattr(field, 'relation_type', '') == 'bind' and field.related_field_id:
        source_values = request.POST.getlist(f'custom_field_{field.related_field_id}')
        related_values = request.POST.getlist(field_key)
        return _serialize_customer_related_field_value(source_values, related_values)
    if getattr(field, 'relation_enabled', False) and getattr(field, 'relation_type', '') == 'calculate':
        return _calculate_customer_related_value(field, request)
    if field.field_type == 'list':
        return _serialize_customer_list_field_value(request.POST.getlist(field_key))
    if getattr(field, 'relation_enabled', False) and getattr(field, 'relation_type', '') == 'copy' and field.related_field_id:
        return request.POST.get(f'custom_field_{field.related_field_id}', '')
    return request.POST.get(field_key, '')


_FIELD_MANAGEMENT_EMBEDDED_PARAM = '_field_management_embedded'


def _field_management_url(tab_id):
    return f"{reverse('customer:customer_field_management')}?tab={tab_id}"


def _is_embedded_field_management_request(request):
    return request.GET.get(_FIELD_MANAGEMENT_EMBEDDED_PARAM) == '1'


@login_required
def customer_field_page(request):
    """客户字段页面"""
    return redirect(_field_management_url('customer-field'))


@login_required
def customer_field_management(request):
    """统一承载客户、跟进和订单的字段配置页面。"""
    tab_definitions = (
        ('customer-field', '客户字段', 'view_customer_field', 'customer:customer_field_list'),
        ('customer-source', '客户来源', 'view_customer_source', 'customer:customer_source_list'),
        ('customer-grade', '客户等级', 'view_customer_grade', 'customer:customer_grade_list'),
        ('customer-intent', '客户意向', 'view_customer_intent', 'customer:customer_intent_list'),
        ('follow-field', '跟进字段', 'view_follow_field', 'customer:follow_field_list'),
        ('order-field', '订单字段', 'view_order_field', 'customer:order_field_list'),
    )
    is_superuser = getattr(request.user, 'is_superuser', False)
    tabs = [
        {
            'id': tab_id,
            'title': title,
            'url': (
                f"{reverse(url_name)}?{_FIELD_MANAGEMENT_EMBEDDED_PARAM}=1"
                '&embedded=1'
            ),
        }
        for tab_id, title, permission, url_name in tab_definitions
        if is_superuser or request.user.has_perm(f'user.{permission}')
    ]

    requested_tab = request.GET.get('tab', '')
    available_tab_ids = {tab['id'] for tab in tabs}
    active_tab = requested_tab if requested_tab in available_tab_ids else ''
    if not active_tab and tabs:
        active_tab = tabs[0]['id']

    return render(request, 'customer/field_management.html', {
        'tabs': tabs,
        'active_tab': active_tab,
    })


@login_required
def customer_field_list(request):
    if not _is_embedded_field_management_request(request):
        return redirect(_field_management_url('customer-field'))
    return generic_list_view(
        request,
        CustomerField,
        'customer/customer_field_list.html',
        search_fields=['name', 'field_name']
    )


@login_required
def customer_field_form(request, pk=None):
    return generic_form_view(
        request,
        CustomerField,
        CustomerFieldForm,
        'customer/customer_field_form.html',
        'customer:customer_field_list',
        pk
    )


@login_required
def customer_field_list_data(request):
    try:
        search = request.GET.get('search', '')
        page = int(request.GET.get('page', 1))
        limit = CommonService.get_page_size(request, 20)
        
        queryset = CustomerField.objects.filter(delete_time=0).select_related('related_field')
        
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(field_name__icontains=search))
        
        queryset = queryset.order_by('sort', 'id')
        
        paginator = Paginator(queryset, limit)
        page_obj = paginator.get_page(page)
        
        data = []
        for obj in page_obj:
            data.append({
                'id': obj.id,
                'name': obj.name,
                'field_name': obj.field_name,
                'field_type': obj.field_type,
                'field_type_display': obj.get_field_type_display(),
                'is_required': obj.is_required,
                'is_unique': obj.is_unique,
                'relation_enabled': obj.relation_enabled,
                'related_field_name': obj.related_field.name if obj.related_field else '',
                'relation_type': obj.relation_type,
                'relation_type_display': obj.get_relation_type_display() if obj.relation_enabled else '',
                'calculation_type': obj.calculation_type,
                'calculation_type_display': obj.get_calculation_type_display() if getattr(obj, 'calculation_type', '') else '',
                'formula_expression': getattr(obj, 'formula_expression', '') or '',
                'is_list_display': obj.is_list_display,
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
def customer_field_toggle(request, pk):
    try:
        obj = get_object_or_404(CustomerField, pk=pk, delete_time=0)
        obj.status = 1 - obj.status
        obj.save()
        
        status_text = '启用' if obj.status == 1 else '禁用'
        return JsonResponse({'code': 0, 'msg': f'客户字段已{status_text}'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})


@login_required
def customer_field_delete(request, pk):
    try:
        obj = get_object_or_404(CustomerField, pk=pk, delete_time=0)
        obj.delete_time = int(timezone.now().timestamp())
        obj.save()
        
        return JsonResponse({'code': 0, 'msg': '删除成功'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


