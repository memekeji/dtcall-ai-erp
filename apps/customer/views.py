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
from .models import (
    Customer, CustomerGrade, CustomerSource, CustomerIntent, SpiderTask, 
    Contact, FollowRecord, CallRecord, CustomerField, CustomerCustomFieldValue,
    CustomerOrder, CustomerContract, CustomerOrderCustomFieldValue, FollowField,
    OrderField
)
# 财务模块导入
# 用户模型导入
from apps.user.models.admin import Admin
from .forms import CustomerForm, ContactFormSet, CustomerFieldForm, FollowFieldForm, OrderFieldForm
from .forms import CustomerSourceForm, CustomerGradeForm, CustomerIntentForm
from .serializers import CustomerFieldSerializer
from .crm.permissions import (
    customer_scope,
    exact_legacy_share_ids,
    get_scoped_customer,
    opportunity_scope,
)
from .crm.services import opportunity_risk_signals

logger = logging.getLogger(__name__)
ORDER_REMINDER_CHANNELS = frozenset({'email', 'sms'})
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


def _normalize_public_website_url(value):
    raw_url = str(value or '').strip()
    if not raw_url or any(char.isspace() for char in raw_url):
        return ''
    if raw_url.startswith('//'):
        raw_url = f'https:{raw_url}'
    parsed = urlsplit(raw_url)
    if not parsed.scheme:
        raw_url = f'https://{raw_url}'
        parsed = urlsplit(raw_url)
    if parsed.scheme.casefold() not in {'http', 'https'}:
        return ''
    try:
        hostname = parsed.hostname
        parsed.port
    except ValueError:
        return ''
    if (
        not hostname
        or '.' not in hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        return ''
    return urlunsplit((
        parsed.scheme.casefold(),
        parsed.netloc,
        parsed.path or '/',
        parsed.query,
        '',
    ))


def _is_public_url(value):
    return bool(_normalize_public_website_url(value))


def _spider_keyword_source_configured():
    from apps.spider.spiders.tianyancha_spider import TianyanchaSpider

    return TianyanchaSpider().access_configured


def _is_generated_spider_remark(value):
    lines = str(value or '').lstrip().splitlines()
    return bool(lines and lines[0].strip().startswith('来源任务:'))


def _contact_from_candidate(candidate):
    value = dict(candidate.value)
    value['source_url'] = candidate.source_url
    value['evidence_snippet'] = candidate.evidence_snippet
    return value


def _has_contact_channel(contact):
    return bool((contact.get('phone') or '').strip() or (contact.get('email') or '').strip())


def _infer_customer_region(address):
    address = re.sub(r'\s+', '', str(address or ''))
    if not address:
        return '', '', ''

    province_match = re.match(
        r'^(北京市|上海市|天津市|重庆市|香港特别行政区|澳门特别行政区|'
        r'.{2,8}?省|.{2,10}?自治区)',
        address,
    )
    province = province_match.group(1) if province_match else ''
    remainder = address[len(province):] if province else address

    if province in MUNICIPALITIES:
        city = province
    else:
        city_match = re.match(r'^(.{2,10}?(?:市|自治州|地区|盟))', remainder)
        city = city_match.group(1) if city_match else ''
        if city:
            remainder = remainder[len(city):]

    district_match = re.match(r'^(.{2,10}?(?:新区|区|县|旗|县级市))', remainder)
    district = district_match.group(1) if district_match else ''
    return province, city, district


def _infer_customer_industry_id(industry_name, business_scope=''):
    text = f'{industry_name or ""} {business_scope or ""}'
    for industry_id, keywords in CUSTOMER_INDUSTRY_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return industry_id
    return 0


def _public_profile_customer_values(profile):
    address = profile.get('operating_address') or profile.get('registered_address') or ''
    province, city, district = _infer_customer_region(address)
    return {
        'address': address[:255],
        'province': province,
        'city': city,
        'district': district,
        'industry_id': _infer_customer_industry_id(
            profile.get('industry_name'),
            profile.get('business_scope'),
        ),
        'tax_address': (profile.get('registered_address') or '')[:255],
        'tax_num': (profile.get('unified_credit_code') or '')[:50],
        'content': profile.get('registration_status', ''),
        'market': profile.get('business_scope', ''),
    }


def collect_public_website_customer(url, company_name=''):
    from apps.spider.connectors.website import WebsiteConnector

    connector = WebsiteConnector(max_pages=6, max_depth=1)
    try:
        discovered, _ = connector.discover(
            {
                'website_url': url,
                'company_name': company_name,
            }
        )
        contacts = []
        profile = {}
        records = {}
        first_document = None
        for candidate in discovered:
            document = connector.fetch(candidate)
            if first_document is None:
                first_document = document
            for field_name, value in connector.extract_enterprise_profile(document).items():
                if value not in (None, ''):
                    if field_name == 'extended_fields' and isinstance(value, dict):
                        profile.setdefault(field_name, {}).update(value)
                        continue
                    profile.setdefault(field_name, value)
            contacts.extend(
                _contact_from_candidate(contact)
                for contact in connector.extract(document)
            )
            for record_name, record_values in connector.extract_enterprise_records(document).items():
                records.setdefault(record_name, []).extend(record_values)
    finally:
        connector.close()

    contacts = list({(
        contact.get('name', ''),
        contact.get('position', ''),
        contact.get('phone', ''),
        contact.get('email', ''),
    ): contact for contact in contacts}.values())
    source_url = (
        contacts[0].get('source_url')
        if contacts
        else (first_document.source_url if first_document else url)
    )
    inferred_name = ''
    if first_document is not None:
        inferred_name = str(first_document.metadata.get('site_identity', '')).strip()
    if not inferred_name:
        inferred_name = (urlsplit(url).hostname or url).strip()
    source_urls = list(dict.fromkeys(candidate.source_url for candidate in discovered))
    if source_urls:
        profile['source_urls'] = source_urls
    return {
        'name': (company_name or profile.get('name') or inferred_name).strip(),
        'source_url': source_url,
        'contacts': contacts,
        'profile': profile,
        'records': records,
        'evidence_count': len(discovered),
    }


def _sip_get(url, **kwargs):
    """请求内网SIP服务时忽略系统代理，避免内网地址被本机代理劫持。"""
    session = requests.Session()
    session.trust_env = False
    try:
        return session.get(url, **kwargs)
    finally:
        session.close()


def _get_sip_server_url():
    sip_server_url = config_service.get_config('sip_server_url', 'http://192.168.1.200:9078')
    return f"{sip_server_url.rstrip('/')}" if sip_server_url else "http://192.168.1.200:9078"


def _sip_connection_error_message(url):
    return (
        f"SIP服务器连接失败：无法连接到 {url}。"
        "请检查系统配置中的SIP服务地址和端口是否正确，"
        "并确认LYCC/SIP服务已启动且防火墙已放行该端口。"
    )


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


class CustomerListView(LoginRequiredMixin, ListView):
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = Customer
    template_name = 'customer/customer_list.html'
    context_object_name = 'customers'
    
    def get_queryset(self):
        # 只返回未删除的客户记录，并预加载关联外键以解决 N+1 查询问题
        return customer_scope(
            self.request.user,
            super().get_queryset().select_related('customer_source'),
        )
        
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # 获取客户来源和等级信息
        context['sources'] = CustomerSource.objects.filter(status=1, delete_time=0)
        context['grades'] = CustomerGrade.objects.filter(status=1, delete_time=0)
        
        # 获取客户意向信息
        context['intents'] = CustomerIntent.objects.filter(status=1, delete_time=0)
        
        # 从JSON文件读取完整的省市数据
        import json
        import os
        
        json_file_path = os.path.join(settings.BASE_DIR, 'static', 'json', '全国省市区.json')
        
        try:
            with open(json_file_path, 'r', encoding='utf-8') as f:
                province_city_data = json.load(f)
            
            # 获取所有省份数据
            provinces_data = province_city_data.get('00', {})
            context['provinces'] = list(provinces_data.values())
            
            # 构建省市映射关系
            province_city_map = {}
            for province_key in province_city_data:
                if province_key != '00':  # 跳过省份数据
                    # 获取省份名称（通过键值对应）
                    province_name = provinces_data.get(province_key, '')
                    if province_name:
                        cities_data = province_city_data.get(province_key, {})
                        province_city_map[province_name] = list(cities_data.values())
            
            context['cities'] = province_city_map
            
        except Exception as e:
            # 如果JSON文件读取失败，使用客户数据中的省市数据作为备选
            provinces = Customer.objects.filter(delete_time=0, province__isnull=False).exclude(province='').values_list('province', flat=True).distinct()
            
            # 构建简单的省市映射（基于现有客户数据）
            province_city_map = {}
            for province in provinces:
                cities = Customer.objects.filter(delete_time=0, province=province, city__isnull=False).exclude(city='').values_list('city', flat=True).distinct()
                province_city_map[province] = sorted(cities)
            
            context['provinces'] = sorted(provinces)
            context['cities'] = province_city_map
        
        # 获取启用的客户字段，用于动态生成表格列
        custom_fields = list(CustomerField.objects.filter(
            status=True, 
            delete_time=0, 
            is_list_display=True
        ).order_by('sort', 'id'))
        context['custom_fields'] = custom_fields
        from apps.common.custom_fields import get_list_custom_field_data
        extension_fields, _ = get_list_custom_field_data(self.request.user, Customer, [])
        context['extension_columns'] = [{'field': f'extension_{field.key}', 'title': field.name}
                                        for field in extension_fields]
        
        # 添加用户权限信息
        context['is_superuser'] = hasattr(self.request.user, 'is_superuser') and self.request.user.is_superuser
        context['customer_column_settings'] = _get_customer_list_column_settings(
            self.request.user,
            custom_fields,
            is_superuser=context['is_superuser'],
        )
        context['customer_column_settings_options_json'] = json.dumps(
            context['customer_column_settings']['options'],
            ensure_ascii=False,
        )
        context['customer_visible_column_keys_json'] = json.dumps(
            context['customer_column_settings']['visible_keys'],
            ensure_ascii=False,
        )
        
        return context


class CustomerListSimpleView(LoginRequiredMixin, TemplateView):
    login_url = '/user/login/'
    redirect_field_name = 'next'
    template_name = 'customer/customer_list.html'


class CustomerListDataView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        try:
            # 获取客户列表数据，并使用annotate添加实体关联计数
            queryset = customer_scope(request.user)
            
            # 添加实体关联计数
            queryset = queryset.annotate(
                # 订单计数
                order_count=Count('orders', filter=models.Q(orders__delete_time=0)),
                # 合同计数
                contract_count=Count('contracts', filter=models.Q(contracts__delete_time=0)),
                # 项目计数
                project_count=Count('projects'),
                # 发票计数
                invoice_count=Count('invoices', filter=models.Q(invoices__delete_time=0))
            )
            
            # Customer visibility is shared with details, APIs, AI and actions.
            # Keep the historical list behavior of hiding public-pool records.
            queryset = queryset.filter(belong_uid__gt=0)
            
            # 获取视图类型（列表视图或卡片视图）
            view_type = request.GET.get('view_type', 'list')  # 默认为列表视图
            
            # 根据视图类型设置排序规则
            if view_type == 'card':
                # 卡片视图：按ID降序排序，因为services__sort无法解析
                queryset = queryset.order_by('-id')
            else:
                # 列表视图：按ID降序排序
                queryset = queryset.order_by('-id')
            
            # 获取自定义字段定义
            custom_fields = CustomerField.objects.filter(delete_time=0, status=True)
            serialized_fields = CustomerFieldSerializer(custom_fields, many=True).data
            
            # 处理搜索条件
            customer_name = request.GET.get('customer_name', '')
            contact_name = request.GET.get('contact_name', '')
            phone = request.GET.get('phone', '')
            
            if customer_name:
                queryset = queryset.filter(name__icontains=customer_name)
            if contact_name:
                queryset = queryset.filter(contacts__contact_person__icontains=contact_name)
            if phone:
                queryset = queryset.filter(contacts__phone__icontains=phone)
            
            # 处理筛选条件
            customer_source = request.GET.get('customer_source', '')
            customer_grade = request.GET.get('customer_grade', '')
            customer_intent = request.GET.get('customer_intent', '')
            customer_intent_id = request.GET.get('customer_intent_id', '')
            province = request.GET.get('province', '')
            city = request.GET.get('city', '')
            
            if customer_source:
                queryset = queryset.filter(customer_source__title=customer_source)
            if customer_grade:
                queryset = queryset.filter(grade_id__in=CustomerGrade.objects.filter(title=customer_grade).values_list('id', flat=True))
            if customer_intent_id:
                if customer_intent_id == '__uncategorized__':
                    active_intent_ids = CustomerIntent.objects.filter(
                        status=1,
                        delete_time=0
                    ).values_list('id', flat=True)
                    queryset = queryset.exclude(services_id__in=active_intent_ids)
                else:
                    try:
                        queryset = queryset.filter(services_id=int(customer_intent_id))
                    except (TypeError, ValueError):
                        queryset = queryset.none()
            if customer_intent:
                queryset = queryset.filter(services_id__in=CustomerIntent.objects.filter(name=customer_intent).values_list('id', flat=True))
            if province:
                queryset = queryset.filter(province=province)
            if city:
                queryset = queryset.filter(city=city)
            
            # 处理自定义字段筛选
            for field in custom_fields:
                filter_key = f'custom_filter_{field.id}'
                filter_value = request.GET.get(filter_key, '')
                if filter_value:
                    queryset = queryset.filter(custom_fields__field_id=field.id, custom_fields__value=filter_value)

            queryset = queryset.distinct()
            
            # 添加预取操作
            queryset = queryset.prefetch_related(
                Prefetch(
                    'contacts',
                    queryset=Contact.objects.order_by('-is_primary', 'id'),
                    to_attr='list_contacts',
                ),
                Prefetch('custom_fields',
                    queryset=CustomerCustomFieldValue.objects.select_related('field'),
                    to_attr='custom_field_values'
                ),
                Prefetch('follow_records',
                    queryset=FollowRecord.objects.filter(delete_time=0).order_by('-follow_time'),
                    to_attr='latest_follow_records'
                )
            )

            # 处理分页
            page, _ = get_pagination_params(request)
            limit = CommonService.get_page_size(request, 20)
            start = (page - 1) * limit
            end = start + limit

            total_count = queryset.count()
            paginated_queryset = queryset[start:end]

            # 获取基础数据映射
            sources_map = SystemCache.get_dict('customer_sources')
            if sources_map is None:
                sources_map = {s.id: s.title for s in CustomerSource.objects.filter(delete_time=0)}
                SystemCache.set_dict('customer_sources', sources_map)
            
            grades_map = SystemCache.get_dict('customer_grades')
            if grades_map is None:
                grades_map = {g.id: g.title for g in CustomerGrade.objects.filter(delete_time=0)}
                SystemCache.set_dict('customer_grades', grades_map)
            
            intents_map = SystemCache.get_dict('customer_intents')
            if intents_map is None:
                intents_map = {i.id: i.name for i in CustomerIntent.objects.filter(delete_time=0)}
                SystemCache.set_dict('customer_intents', intents_map)
            
            # 构建用户ID到姓名的映射
            paginated_queryset = list(paginated_queryset)
            from apps.common.custom_fields import get_list_custom_field_data
            _, extension_values = get_list_custom_field_data(request.user, Customer, paginated_queryset)
            user_ids = {
                item.belong_uid for item in paginated_queryset
                if item.belong_uid and item.belong_uid > 0
            }
            users_map = {u.id: u.name for u in Admin.objects.filter(id__in=user_ids)}
            
            # 格式化数据
            items = []
            for item in paginated_queryset:
                # 获取主要联系人信息
                contacts = getattr(item, 'list_contacts', [])
                primary_contact = contacts[0] if contacts else None
                
                contact_name = primary_contact.contact_person if primary_contact else ''
                phone = primary_contact.phone if primary_contact else ''
                email = primary_contact.email if primary_contact else ''
                
                # 获取最近跟进时间
                latest_followup_time = ''
                latest_followup = ''
                if hasattr(item, 'latest_follow_records') and item.latest_follow_records:
                    latest_follow_record = item.latest_follow_records[0]  # 按时间降序排列，第一个就是最新的
                    latest_followup_time = latest_follow_record.follow_time.strftime('%Y-%m-%d %H:%M:%S') if latest_follow_record.follow_time else ''
                    latest_followup = latest_follow_record.content or latest_followup_time
                
                # 获取客户归属信息
                customer_owner = ''
                if item.belong_uid and item.belong_uid > 0:
                    customer_owner = users_map.get(item.belong_uid, '')
                else:
                    customer_owner = '公海客户'
                
                item_data = {
                'id': item.id,
                'name': item.name,
                'contact_name': contact_name,
                'phone': phone,
                'email': email,
                'address': item.address,
                'create_time': item.create_time.strftime('%Y-%m-%d %H:%M:%S') if item.create_time else '',
                'customer_source': sources_map.get(item.customer_source_id, ''),
                'customer_grade': grades_map.get(item.grade_id, ''),
                'customer_intent_id': item.services_id,
                'customer_intent': intents_map.get(item.services_id, '未分类'),
                'customer_owner': customer_owner,  # 添加客户归属字段
                'latest_followup': latest_followup,
                'latest_followup_time': latest_followup_time,
                'intent_sort': getattr(item, 'intent_sort', 999),  # 添加意向排序值
                # 添加实体关联计数
                'order_count': getattr(item, 'order_count', 0),
                'contract_count': getattr(item, 'contract_count', 0),
                'project_count': getattr(item, 'project_count', 0),
                'invoice_count': getattr(item, 'invoice_count', 0),
                'payment_count': getattr(item, 'payment_count', 0)
            }
                
                # 添加自定义字段值
                for cfv in item.custom_field_values:
                    item_data[f'custom_{cfv.field.id}'] = _display_customer_custom_field_value(
                        cfv.field,
                        cfv.value,
                    )
                
                item_data.update({f'extension_{key}': value
                                  for key, value in extension_values.get(str(item.pk), {}).items()})
                items.append(item_data)

            return JsonResponse({
                'code': 0,
                'msg': '',
                'count': total_count,
                'data': items,
                'custom_fields': serialized_fields
            })
        except Exception as e:
            logger.error(f"Error processing customer list data: {str(e)}", exc_info=True)
            return JsonResponse({
                'code': 500,
                'msg': f'Server error: {str(e)}',
                'data': []
            }, status=500)


class CustomerCreateView(LoginRequiredMixin, CreateView):
    form_class = CustomerForm
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = Customer
    template_name = 'customer/customer_form.html'
    success_url = reverse_lazy('customer:customer_list')

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        from apps.common.custom_fields import add_custom_fields_to_form
        form._generic_custom_fields = add_custom_fields_to_form(
            form, Customer, self.object, self.request.user, action='add',
        )
        return form
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # 获取启用的自定义字段
        custom_fields = CustomerField.objects.filter(status=True, delete_time=0).select_related('related_field').order_by('sort', 'id')
        
        _prepare_customer_custom_fields(custom_fields)
        
        context['custom_fields'] = custom_fields
        context['custom_field_form_fields'] = [
            context['form'][f'custom_field_{field.key}']
            for field in getattr(context['form'], '_generic_custom_fields', [])
        ]
        
        # 联系人表单集
        if self.request.POST:
            context['contact_formset'] = ContactFormSet(self.request.POST, instance=self.object)
        else:
            context['contact_formset'] = ContactFormSet(instance=self.object)
        
        return context
    
    def form_valid(self, form):
        context = self.get_context_data()
        contact_formset = context['contact_formset']
        
        with transaction.atomic():
            # 设置客户归属用户ID为当前登录用户
            form.instance.belong_uid = self.request.user.id
            form.instance.admin_id = self.request.user.id
            # 设置初始状态值确保通过列表过滤条件
            form.instance.delete_time = 0
            form.instance.intent_status = 1
            # 设置归属时间为当前时间
            form.instance.belong_time = int(timezone.now().timestamp())
            
            try:
                with transaction.atomic():
                    self.object = form.save()
                    if getattr(form, '_generic_custom_fields', None):
                        from apps.common.custom_fields import save_form_custom_field_values
                        save_form_custom_field_values(
                            self.request.user, Customer, self.object,
                            form._generic_custom_fields, form.cleaned_data, action='add',
                        )
            except IntegrityError:
                if Customer.objects.filter(name=form.cleaned_data.get('name')).exists():
                    form.add_error('name', '客户名称已存在')
                    return self.form_invalid(form)
                raise
            
            # 处理主要联系人的单选逻辑
            primary_contact_value = self.request.POST.get('primary_contact')
            
            # 保存联系人信息
            if contact_formset.is_valid():
                contact_formset.instance = self.object
                contacts = contact_formset.save()
                
                # 处理主要联系人设置
                if primary_contact_value and contacts:
                    # 先将所有联系人设为非主要
                    Contact.objects.filter(customer=self.object).update(is_primary=False)
                    
                    # 根据primary_contact的值设置主要联系人
                    if primary_contact_value.isdigit():
                        # 如果是数字，表示是新添加的联系人索引
                        contact_index = int(primary_contact_value)
                        if contact_index < len(contacts):
                            contacts[contact_index].is_primary = True
                            contacts[contact_index].save()
                    else:
                        # 如果不是数字，可能是联系人ID
                        try:
                            contact_id = int(primary_contact_value)
                            Contact.objects.filter(id=contact_id, customer=self.object).update(is_primary=True)
                        except (ValueError, TypeError):
                            pass
            else:
                return self.form_invalid(form)
            
            # 处理自定义字段
            self.save_custom_fields()
            
            selected_targets = _get_selected_auto_create_targets(
                self.request,
                'contract',
                'order',
                'project',
            )
            if selected_targets:
                try:
                    self._auto_generate_related_records(
                        self.object,
                        self.request.user,
                        selected_targets,
                    )
                except Exception as auto_gen_error:
                    # 记录错误但不影响客户创建
                    logger.error(f"自动生成相关记录失败: {str(auto_gen_error)}")
            
            # 添加操作日志
            SystemLog.objects.create(
                user=self.request.user,
                log_type='create',
                module='客户管理',
                action='创建客户',
                content=f'成功创建客户: {self.object.name}',
                ip_address=self.request.META.get('REMOTE_ADDR'),
                user_agent=self.request.META.get('HTTP_USER_AGENT', '')
            )
        
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'code': 0,
                'msg': '客户添加成功',
                'data': {'customer_id': self.object.id},
            })

        messages.success(self.request, '客户添加成功！')
        # 直接使用reverse生成URL进行重定向，确保重定向正确执行
        from django.urls import reverse
        return HttpResponseRedirect(reverse('customer:customer_list'))
    
    def _auto_generate_related_records(self, customer, user, selected_targets):
        """
        根据用户勾选结果生成与客户相关的记录：合同、订单、项目
        """
        import time
        
        if 'contract' in selected_targets:
            try:
                from apps.customer.models import CustomerContract
                CustomerContract.objects.create(
                    customer_id=customer.id,
                    name=f"{customer.name}合同",
                    contract_number=f"CONT-CUST-{customer.id}-{int(time.time())}",
                    amount=0,
                    sign_date=timezone.now().date(),
                    end_date=None,
                    status='pending',
                    create_user_id=user.id,
                    auto_generated=True,
                )
            except Exception as e:
                logger.error(f"创建CustomerContract记录失败: {e}")

            try:
                from apps.contract.models import Contract
                Contract.objects.create(
                    customer_id=customer.id,
                    customer=customer.name,
                    code=f"CONTRACT-{customer.id}-{int(time.time())}",
                    name=f"{customer.name}销售合同",
                    cate_id=1,
                    types=1,
                    admin_id=user.id,
                    prepared_uid=user.id,
                    cost=0.00,
                    check_status=0,
                    delete_time=0,
                    auto_generated=True,
                )
            except Exception as e:
                logger.error(f"创建Contract记录失败: {e}")

        if 'order' in selected_targets:
            try:
                from apps.customer.models import CustomerOrder
                CustomerOrder.objects.create(
                    customer_id=customer.id,
                    order_number=f"ORD-CUST-{customer.id}-{int(time.time())}",
                    product_name=f"{customer.name}相关产品",
                    amount=0,
                    order_date=timezone.now().date(),
                    status='pending',
                    description=f"客户{customer.name}相关订单",
                    create_user_id=user.id,
                    auto_generated=True,
                )
            except Exception as e:
                logger.error(f"创建客户订单记录失败: {e}")

        if 'project' in selected_targets:
            try:
                from apps.project.models import Project
                Project.objects.create(
                    customer_id=customer.id,
                    name=f"{customer.name}项目",
                    code=f"PROJ-CUST-{customer.id}-{int(time.time())}",
                    budget=0,
                    start_date=None,
                    end_date=None,
                    status=1,
                    creator=user,
                    auto_generated=True,
                )
            except Exception as e:
                logger.error(f"创建项目记录失败: {e}")
    
    def form_invalid(self, form):
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'code': 1,
                'msg': '表单验证失败，请检查输入信息',
                'errors': form.errors.get_json_data(),
            }, status=400)
        messages.error(self.request, '表单验证失败，请检查输入信息')
        return super().form_invalid(form)
    
    def save_custom_fields(self):
        """保存自定义字段值"""
        custom_fields = CustomerField.objects.filter(status=True, delete_time=0).select_related('related_field').order_by('sort', 'id')
        
        for field in custom_fields:
            field_value = _get_customer_custom_field_post_value(self.request, field)
            
            # 创建或更新字段值
            CustomerCustomFieldValue.objects.update_or_create(
                customer=self.object,
                field=field,
                defaults={'value': field_value}
            )


class CustomerUpdateView(LoginRequiredMixin, UpdateView):
    form_class = CustomerForm
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = Customer
    template_name = 'customer/customer_form.html'
    success_url = reverse_lazy('customer:customer_list')
    
    def get_queryset(self):
        queryset = customer_scope(self.request.user).select_related(
            'enterprise_profile'
        )

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        from apps.common.custom_fields import add_custom_fields_to_form
        form._generic_custom_fields = add_custom_fields_to_form(
            form, Customer, self.object, self.request.user, action='change',
        )
        return form
        return visible_customer_queryset(
            self.request.user,
            queryset,
            require_detail_permission=True,
        )
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # 获取启用的自定义字段
        custom_fields = CustomerField.objects.filter(status=True, delete_time=0).select_related('related_field').order_by('sort', 'id')
        
        # 获取当前客户的自定义字段值
        current_values = {}
        for cfv in CustomerCustomFieldValue.objects.filter(customer=self.object):
            current_values[cfv.field_id] = cfv.value
        
        _prepare_customer_custom_fields(custom_fields, current_values)
        
        context['custom_fields'] = custom_fields
        context['custom_field_form_fields'] = [
            context['form'][f'custom_field_{field.key}']
            for field in getattr(context['form'], '_generic_custom_fields', [])
        ]
        
        # 联系人表单集
        if self.request.POST:
            context['contact_formset'] = ContactFormSet(self.request.POST, instance=self.object)
        else:
            context['contact_formset'] = ContactFormSet(instance=self.object)
        
        return context
    
    def form_valid(self, form):
        context = self.get_context_data()
        contact_formset = context['contact_formset']
        
        with transaction.atomic():
            try:
                with transaction.atomic():
                    self.object = form.save()
                    if getattr(form, '_generic_custom_fields', None):
                        from apps.common.custom_fields import save_form_custom_field_values
                        save_form_custom_field_values(
                            self.request.user, Customer, self.object,
                            form._generic_custom_fields, form.cleaned_data, action='change',
                        )
            except IntegrityError:
                if Customer.objects.filter(name=form.cleaned_data.get('name')).exclude(pk=self.object.pk).exists():
                    form.add_error('name', '客户名称已存在')
                    return self.form_invalid(form)
                raise
            
            # 处理主要联系人的单选逻辑
            primary_contact_value = self.request.POST.get('primary_contact')
            
            # 保存联系人信息
            if contact_formset.is_valid():
                contact_formset.instance = self.object
                contacts = contact_formset.save(commit=False)
                
                # 处理删除标记的联系人
                for contact in contact_formset.deleted_objects:
                    contact.delete()
                
                # 保存新建和修改的联系人
                for contact in contacts:
                    contact.save()
                
                # 处理主要联系人设置
                if primary_contact_value:
                    # 先将所有联系人设为非主要
                    Contact.objects.filter(customer=self.object).update(is_primary=False)
                    
                    # 根据primary_contact的值设置主要联系人
                    try:
                        contact_id = int(primary_contact_value)
                        Contact.objects.filter(id=contact_id, customer=self.object).update(is_primary=True)
                    except (ValueError, TypeError):
                        # 如果转换失败，可能是新添加的联系人索引
                        if primary_contact_value.isdigit():
                            contact_index = int(primary_contact_value)
                            if contact_index < len(contacts):
                                contacts[contact_index].is_primary = True
                                contacts[contact_index].save()
            else:
                return self.form_invalid(form)
            
            # 处理自定义字段
            self.save_custom_fields()
            
            # 添加操作日志
            SystemLog.objects.create(
                user=self.request.user,
                log_type='update',
                module='客户管理',
                action='更新客户',
                content=f'成功更新客户: {self.object.name}',
                ip_address=self.request.META.get('REMOTE_ADDR'),
                user_agent=self.request.META.get('HTTP_USER_AGENT', '')
            )
        
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'code': 0,
                'msg': '客户信息更新成功',
                'data': {'customer_id': self.object.id},
            })

        messages.success(self.request, '客户信息更新成功！')
        # 直接使用reverse生成URL进行重定向，确保重定向正确执行
        from django.urls import reverse
        return HttpResponseRedirect(reverse('customer:customer_list'))
    
    def form_invalid(self, form):
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'code': 1,
                'msg': '表单验证失败，请检查输入信息',
                'errors': form.errors.get_json_data(),
            }, status=400)
        messages.error(self.request, '表单验证失败，请检查输入信息')
        return super().form_invalid(form)
    
    def save_custom_fields(self):
        """保存自定义字段值"""
        custom_fields = CustomerField.objects.filter(status=True, delete_time=0).select_related('related_field').order_by('sort', 'id')
        
        for field in custom_fields:
            field_value = _get_customer_custom_field_post_value(self.request, field)
            
            # 创建或更新字段值
            CustomerCustomFieldValue.objects.update_or_create(
                customer=self.object,
                field=field,
                defaults={'value': field_value}
            )


class CustomerDetailView(LoginRequiredMixin, DetailView):
    model = Customer
    template_name = 'customer/customer_detail.html'
    context_object_name = 'customer'
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def get_queryset(self):
        queryset = Customer.objects.filter(delete_time=0)
        private_customers = customer_scope(self.request.user, queryset)
        public_customers = visible_customer_queryset(
            self.request.user,
            queryset.filter(belong_uid=0, discard_time=0),
            require_detail_permission=True,
        ).distinct()
        # Keep the visibility scopes as subqueries. Combining the QuerySets
        # directly fails when one scope is distinct (team joins) and the other
        # is not, which is valid for administrators and raises in Django.
        return queryset.filter(
            Q(pk__in=private_customers.values('pk'))
            | Q(pk__in=public_customers.values('pk'))
        )
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        current_values = {
            cfv.field_id: cfv.value
            for cfv in CustomerCustomFieldValue.objects.filter(customer=self.object).select_related('field')
        }
        custom_field_values = []
        custom_fields = _prepare_customer_custom_fields(
            CustomerField.objects.filter(status=True, delete_time=0).select_related('related_field').order_by('sort', 'id'),
            current_values,
        )
        for field in custom_fields:
            raw_value = current_values.get(field.id, '')
            list_values = _parse_customer_list_field_value(raw_value) if field.field_type == 'list' else []
            related_rows = [
                row for row in getattr(field, 'related_rows', [])
                if row.get('primary_value') or any(child.get('value') for child in row.get('children', []))
            ]
            custom_field_values.append({
                'id': field.id,
                'name': field.name,
                'field_type': field.field_type,
                'value': _display_customer_custom_field_value(field, raw_value),
                'list_values': list_values,
                'related_rows': related_rows,
                'bound_children': getattr(field, 'bound_children', []),
            })
        
        # 获取基础数据映射
        try:
            customer_grade = CustomerGrade.objects.filter(id=self.object.grade_id, delete_time=0).first()
            customer_intent = CustomerIntent.objects.filter(id=self.object.services_id, delete_time=0).first()
        except:
            customer_grade = None
            customer_intent = None
        
        context['custom_field_values'] = custom_field_values
        context['customer_grade'] = customer_grade
        context['customer_industry'] = CUSTOMER_INDUSTRY_CHOICES.get(self.object.industry_id, '未设置')
        context['customer_intent'] = customer_intent
        context['enterprise_profile'] = getattr(self.object, 'enterprise_profile', None)
        if context['enterprise_profile']:
            from apps.spider.models import (
                EnterpriseAppStoreListing,
                EnterpriseAnnualReport,
                EnterpriseCertificate,
                EnterpriseDigitalProduct,
                EnterpriseFinancing,
                EnterpriseFiling,
                EnterpriseIPAsset,
                EnterpriseJobPosting,
                EnterpriseKeyPerson,
                EnterpriseNews,
                EnterprisePatent,
                EnterprisePublicRecord,
                EnterpriseShareholder,
                EnterpriseSoftwareCopyright,
                EnterpriseTender,
                EnterpriseTrademark,
                EnterpriseLegalRisk,
                EnterprisePublicChannel,
                EnterpriseRelationship,
                EnterpriseWebAsset,
                EnterpriseWebsiteResolution,
            )
            profile = context['enterprise_profile']
            context['enterprise_evidence'] = profile.field_evidence.select_related(
                'document',
            ).order_by('-is_current', '-observed_at', 'id')[:100]
            filings = EnterpriseFiling.objects.filter(profile=profile).prefetch_related(
                'extra_field_rows',
            )
            context['enterprise_records'] = {
                'shareholders': EnterpriseShareholder.objects.filter(profile=profile),
                'key_persons': EnterpriseKeyPerson.objects.filter(profile=profile),
                'job_postings': EnterpriseJobPosting.objects.filter(profile=profile),
                'tenders': EnterpriseTender.objects.filter(profile=profile),
                'news': EnterpriseNews.objects.filter(profile=profile),
                'public_records': EnterprisePublicRecord.objects.filter(
                    profile=profile,
                ).order_by('-record_date', 'category', 'id'),
                'ip_assets': EnterpriseIPAsset.objects.filter(profile=profile),
                'filings': filings,
                'current_filings': filings.filter(is_current=True).order_by(
                    '-review_date', 'domain', 'id',
                ),
                'historical_filings': filings.filter(is_current=False).order_by(
                    '-change_date', '-expiry_date', 'domain', 'id',
                ),
                'website_resolutions': EnterpriseWebsiteResolution.objects.filter(
                    profile=profile,
                ).order_by('-is_current', '-resolved_at', 'domain', 'ip_address'),
                'software_copyrights': EnterpriseSoftwareCopyright.objects.filter(
                    profile=profile,
                ).order_by('-approval_date', 'name', 'id'),
                'patents': EnterprisePatent.objects.filter(profile=profile).order_by(
                    '-application_date', 'name', 'id',
                ),
                'trademarks': EnterpriseTrademark.objects.filter(profile=profile).order_by(
                    '-application_date', 'name', 'id',
                ),
                'app_store_listings': EnterpriseAppStoreListing.objects.filter(
                    profile=profile,
                ).order_by('platform', 'marketplace', 'name', 'id'),
                'relationships': EnterpriseRelationship.objects.filter(
                    profile=profile,
                ).order_by('relationship_type', 'name', 'id'),
                'annual_reports': EnterpriseAnnualReport.objects.filter(
                    profile=profile,
                ).order_by('-report_year', 'id'),
                'legal_risks': EnterpriseLegalRisk.objects.filter(
                    profile=profile,
                ).order_by('-decision_date', '-filing_date', 'risk_type', 'id'),
                'web_assets': EnterpriseWebAsset.objects.filter(
                    profile=profile,
                ).order_by('asset_type', 'domain', 'name', 'id'),
                'public_channels': EnterprisePublicChannel.objects.filter(
                    profile=profile,
                ).order_by('channel_type', 'platform', 'name', 'id'),
                'financings': EnterpriseFinancing.objects.filter(profile=profile),
                'certificates': EnterpriseCertificate.objects.filter(profile=profile),
                'digital_products': EnterpriseDigitalProduct.objects.filter(profile=profile),
            }
        else:
            context['enterprise_records'] = {}
            context['enterprise_evidence'] = []
        context['contacts'] = self.object.contacts.all()
        context['follow_records'] = self.object.follow_records.all()[:10]  # 最近10条跟进记录
        context['orders'] = self.object.orders.filter(delete_time=0)[:5]  # 最近5个订单
        
        # 获取项目标准合同模块的合同数据，而不是独立的CustomerContract数据
        try:
            from apps.contract.models import Contract
            context['contracts'] = Contract.objects.filter(customer_id=self.object.id, delete_time=0)[:5]  # 最近5个合同
        except Exception as e:
            logger.error(f"获取标准合同数据失败: {str(e)}")
            context['contracts'] = []
        
        # 获取客户发票记录 - 整合客户模块和财务模块的发票记录
        try:
            from apps.finance.models import Invoice as FinanceInvoice
            from apps.customer.models import CustomerInvoice
            customer_invoices = CustomerInvoice.objects.filter(customer_id=self.object.id, delete_time=0)[:5]
            
            finance_invoices = FinanceInvoice.objects.filter(customer_id=self.object.id).order_by('-id')[:10]
            
            # 合并发票记录，按开票时间排序
            all_invoices = list(customer_invoices) + list(finance_invoices)
            # 去重并排序
            seen_ids = set()
            unique_invoices = []
            for invoice in all_invoices:
                invoice_key = (invoice._meta.label_lower, invoice.id)
                if invoice_key not in seen_ids:
                    seen_ids.add(invoice_key)
                    unique_invoices.append(invoice)
            
            def invoice_sort_key(invoice):
                for field_name in ('issued_at', 'invoice_date', 'created_at', 'create_time', 'open_time'):
                    value = getattr(invoice, field_name, None)
                    if value:
                        if isinstance(value, (int, float)):
                            return float(value)
                        if isinstance(value, datetime):
                            return value.timestamp()
                        if isinstance(value, date):
                            return datetime.combine(value, datetime.min.time()).timestamp()
                return 0

            # 按开票时间排序
            unique_invoices.sort(key=invoice_sort_key, reverse=True)
            
            context['invoices'] = unique_invoices[:10]  # 显示最多10张发票
        except Exception as e:
            logger.error(f"获取发票记录失败: {str(e)}")
            context['invoices'] = []
        
        # 获取客户财务往来记录 - 直接列表显示（按日期排序）
        try:
            from apps.finance.models import Invoice as FinanceInvoice, Income, Payment
            from apps.customer.models import CustomerInvoice
            all_invoices = CustomerInvoice.objects.filter(customer_id=self.object.id, delete_time=0).order_by('-id')[:20]

            all_finance_invoices = FinanceInvoice.objects.filter(customer_id=self.object.id).order_by('-id')[:20]
            finance_invoice_ids = [invoice.id for invoice in all_finance_invoices]

            all_incomes = Income.objects.filter(invoice_id__in=finance_invoice_ids).order_by('-id')[:20]
            
            # 获取所有付款记录（Payment模型）- 暂时不显示付款记录，因为Payment模型与客户没有直接关联
            all_payments = Payment.objects.none()
            
            financial_records = []
            
            for invoice in all_invoices:
                invoice_date = None
                try:
                    if hasattr(invoice, 'open_time') and invoice.open_time > 0:
                        invoice_date = datetime.fromtimestamp(invoice.open_time)
                    elif hasattr(invoice, 'create_time'):
                        invoice_date = datetime.fromtimestamp(invoice.create_time) if isinstance(invoice.create_time, (int, float)) else invoice.create_time
                except:
                    pass
                
                if invoice_date:
                    financial_records.append({
                        'type': 'invoice',
                        'record': invoice,
                        'amount': invoice.amount,
                        'date': invoice_date,
                        'status': '已开票' if getattr(invoice, 'open_status', 0) == 1 else '未开票'
                    })
            
            for invoice in all_finance_invoices:
                invoice_date = None
                try:
                    if hasattr(invoice, 'open_time') and invoice.open_time > 0:
                        invoice_date = datetime.fromtimestamp(invoice.open_time)
                    elif hasattr(invoice, 'create_time'):
                        invoice_date = datetime.fromtimestamp(invoice.create_time) if isinstance(invoice.create_time, (int, float)) else invoice.create_time
                except:
                    pass
                
                if invoice_date:
                    financial_records.append({
                        'type': 'invoice',
                        'record': invoice,
                        'amount': invoice.amount,
                        'date': invoice_date,
                        'status': '已开票' if getattr(invoice, 'open_status', 0) == 1 else '未开票'
                    })
            
            # 处理收款记录
            for income in all_incomes:
                income_date = None
                try:
                    if hasattr(income, 'income_date'):
                        income_date = income.income_date
                    elif hasattr(income, 'create_time'):
                        income_date = datetime.fromtimestamp(income.create_time) if isinstance(income.create_time, (int, float)) else income.create_time
                except:
                    pass
                
                if income_date:
                    financial_records.append({
                        'type': 'income',
                        'record': income,
                        'amount': income.amount,
                        'date': income_date,
                        'status': '已收款'
                    })
            
            # 处理付款记录
            for payment in all_payments:
                payment_date = None
                try:
                    if hasattr(payment, 'payment_date'):
                        payment_date = payment.payment_date
                    elif hasattr(payment, 'create_time'):
                        payment_date = datetime.fromtimestamp(payment.create_time) if isinstance(payment.create_time, (int, float)) else payment.create_time
                except:
                    pass
                
                if payment_date:
                    financial_records.append({
                        'type': 'payment',
                        'record': payment,
                        'amount': payment.amount,
                        'date': payment_date,
                        'status': '已付款'
                    })
            
            # 按日期排序
            financial_records.sort(key=lambda x: x['date'], reverse=True)
            
            # 直接提供按日期排序的财务记录列表
            context['financial_records'] = financial_records[:20]  # 按日期排序的财务记录列表
            
        except Exception as e:
            logger.error(f"获取财务记录失败: {str(e)}")
            context['financial_records'] = []
        
        # 获取客户项目记录
        try:
            from apps.project.models import Project
            context['projects'] = Project.objects.filter(customer_id=self.object.id, delete_time__isnull=True)[:5]  # 最近5个项目
        except:
            context['projects'] = []

        crm_opportunities = list(
            opportunity_scope(self.request.user).filter(customer_id=self.object.id).select_related(
                'pipeline', 'stage', 'owner', 'primary_contact'
            )
        )
        crm_activities = list(
            SalesActivity.active.filter(customer_id=self.object.id).select_related(
                'opportunity', 'owner'
            )[:50]
        )
        crm_tasks = list(
            SalesTask.active.filter(customer_id=self.object.id).select_related(
                'opportunity', 'owner'
            )[:50]
        )
        risk_rows = []
        for opportunity in crm_opportunities:
            signals = opportunity_risk_signals(opportunity)
            if signals:
                risk_rows.append({'opportunity': opportunity, 'signals': signals})
        context['crm_360'] = {
            'opportunities': crm_opportunities,
            'quotes': list(Quote.active.filter(customer_id=self.object.id).select_related('opportunity')[:20]),
            'activities': crm_activities,
            'tasks': crm_tasks,
            'risks': risk_rows,
            'renewals': self.object.contracts.filter(
                delete_time=0,
                end_date__isnull=False,
                end_date__lte=date.today() + timedelta(days=90),
            ).exclude(status__in=('terminated', 'completed')).order_by('end_date')[:20],
            'revenue': {
                'order_amount': self.object.orders.filter(delete_time=0).aggregate(
                    total=models.Sum('amount')
                )['total'] or Decimal('0.00'),
                'contract_amount': self.object.contracts.filter(delete_time=0).aggregate(
                    total=models.Sum('amount')
                )['total'] or Decimal('0.00'),
            },
        }
        
        return context


class CustomerDetailApiView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'
    permission_required = 'customer.view_customer'
    
    def get(self, request, pk):
        try:
            customer = get_scoped_customer(request.user, id=pk)
            
            # 获取主要联系人信息
            primary_contact = customer.contacts.filter(is_primary=True).first()
            contact_person = primary_contact.contact_person if primary_contact else ''
            contact_phone = primary_contact.phone if primary_contact else ''
            
            data = {
                'id': customer.id,
                'name': customer.name,
                'contact_person': contact_person,
                'phone': contact_phone or customer.tax_mobile or '',
                'address': customer.address or '',
            }
            
            return JsonResponse(data, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f'获取客户详情API失败: {str(e)}', exc_info=True)
            return JsonResponse({'error': str(e)}, status=404, json_dumps_params={'ensure_ascii': False})


class CustomerDeleteView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def post(self, request, pk):
        try:
            customer = get_scoped_customer(request.user, id=pk)
            
            # 保存客户名称用于日志记录
            customer_name = customer.name
            
            # 客户从个人列表删除后自动流转至公海：
            # 1. 清除归属人ID
            # 2. 清除部门ID
            # 3. 清除共享ID列表，确保不会再显示在原归属人的客户列表中
            # 4. 保留其他信息
            customer.belong_uid = 0
            customer.belong_did = 0
            customer.share_ids = ''
            customer.save()
            
            # 添加操作日志
            SystemLog.objects.create(
                user=request.user,
                log_type='update',
                module='客户管理',
                action='客户移入公海',
                content=f'将客户 "{customer_name}" 移入公海',
                ip_address=request.META.get('REMOTE_ADDR'),
                user_agent=request.META.get('HTTP_USER_AGENT')
            )
            
            return JsonResponse({'status': 'success', 'msg': '客户已成功移入公海'})
        except Customer.DoesNotExist:
            return JsonResponse({'status': 'error', 'msg': '客户不存在'}, status=404)
        except Exception as e:
            logger.error(f"删除客户失败: {str(e)}")
            return JsonResponse({'status': 'error', 'msg': f'操作失败: {str(e)}'}, status=500)


class CustomerBatchDeleteView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        try:
            data = json.loads(request.body)
            ids = data.get('ids', [])
            if not ids:
                return JsonResponse({'status': 'error', 'message': '未提供客户ID列表'}, status=400)

            requested_ids = {int(value) for value in ids if str(value).isdigit()}
            if not requested_ids:
                return JsonResponse({'status': 'error', 'message': '客户ID格式无效'}, status=400)

            customers = customer_scope(request.user).filter(id__in=requested_ids)
            if customers.count() != len(requested_ids):
                return JsonResponse({'status': 'error', 'message': '客户不存在或无权操作'}, status=404)

            # 批量将客户移入公海：
            # 1. 清除归属人ID
            # 2. 清除部门ID
            # 3. 清除共享ID列表
            updated_count = customers.update(
                belong_uid=0,
                belong_did=0,
                share_ids=''
            )

            # 添加操作日志
            if updated_count > 0:
                customer_names = ', '.join(customers.values_list('name', flat=True))
                SystemLog.objects.create(
                    user=request.user,
                    log_type='delete',
                    module='customer',
                    action='批量删除客户',
                    content=f'成功将{updated_count}个客户移入公海: {customer_names}',
                    ip_address=request.META.get('REMOTE_ADDR', '0.0.0.0'),
                    user_agent=request.META.get('HTTP_USER_AGENT', '')
                )

            return JsonResponse({'status': 'success', 'message': f'成功将{updated_count}个客户移入公海'})
        except Exception as e:
            logger.error(f'批量处理客户失败: {str(e)}')
            return JsonResponse({'status': 'error', 'message': f'操作失败: {str(e)}'}, status=500)


class CustomerBatchImportView(LoginRequiredMixin, TemplateView):
    template_name = 'customer/customer_import.html'
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # 获取基础数据选项，用于导入时的数据映射
        context['customer_sources'] = CustomerSource.objects.filter(status=1, delete_time=0).order_by('sort', 'id')
        context['customer_grades'] = CustomerGrade.objects.filter(status=1, delete_time=0).order_by('sort', 'id')
        context['customer_intents'] = CustomerIntent.objects.filter(status=1, delete_time=0).order_by('sort', 'id')
        custom_fields = CustomerField.objects.filter(status=True, delete_time=0).order_by('sort', 'id')
        context['custom_fields'] = custom_fields
        context['import_fields_json'] = json.dumps(
            _get_customer_import_field_definitions(custom_fields),
            ensure_ascii=False
        )
        
        return context


# 公海客户管理视图
class PublicCustomerListView(LoginRequiredMixin, ListView):
    """公海客户列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = Customer
    template_name = 'customer/public_customer_list.html'
    context_object_name = 'customers'

    def get_queryset(self):
        # 公海客户：没有归属人且未废弃的客户，并预加载关联外键以解决 N+1 查询问题
        return Customer.objects.select_related('customer_source').filter(delete_time=0, belong_uid=0, discard_time=0)

class PublicCustomerListDataView(LoginRequiredMixin, View):
    """公海客户列表数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        try:
            from apps.customer.access import count_unique_public_contacts
            from apps.spider.models import (
                EnterpriseContact,
                EnterpriseProfile,
                EnterpriseTender,
            )

            # 公海客户：没有归属人且未废弃的客户
            queryset = Customer.objects.filter(
                delete_time=0,
                belong_uid=0,
                discard_time=0,
            ).select_related('customer_source', 'enterprise_profile').prefetch_related(
                Prefetch(
                    'contacts',
                    queryset=Contact.objects.order_by('-is_primary', 'id'),
                    to_attr='public_list_contacts',
                )
            )
            
            # 处理搜索
            search = request.GET.get('search', '')
            if search:
                queryset = queryset.filter(name__icontains=search)
            
            # 分页
            page, _ = get_pagination_params(request)
            limit = CommonService.get_page_size(request, 20)
            start = (page - 1) * limit
            end = start + limit
            
            total_count = queryset.count()
            paginated_queryset = queryset[start:end]
            
            paginated_queryset = list(paginated_queryset)
            grade_ids = {
                customer.grade_id for customer in paginated_queryset
                if customer.grade_id > 0
            }
            grades_map = {
                grade.id: grade.title
                for grade in CustomerGrade.objects.filter(id__in=grade_ids)
            }
            customer_ids = [customer.id for customer in paginated_queryset]
            profiles = {
                profile.customer_id: profile
                for profile in EnterpriseProfile.objects.filter(
                    customer_id__in=customer_ids
                )
            }
            profile_ids = [profile.id for profile in profiles.values()]
            contact_rows = {}
            for profile_id, phone, email, name, position in (
                EnterpriseContact.objects.filter(
                    profile_id__in=profile_ids,
                    verification_status=EnterpriseContact.VerificationStatus.VERIFIED,
                ).values_list("profile_id", "phone", "email", "name", "position")
            ):
                contact_rows.setdefault(profile_id, []).append(
                    (phone, email, name, position)
                )
            signal_keys = {}
            for profile_id, project, tender_date, purchaser, bidder in (
                EnterpriseTender.objects.filter(profile_id__in=profile_ids)
                .values_list(
                    "profile_id", "project_name", "tender_date", "purchaser",
                    "winning_bidder",
                )
            ):
                signal_keys.setdefault(profile_id, set()).add(
                    (project, tender_date, purchaser, bidder)
                )
            data = []
            for customer in paginated_queryset:
                # 获取客户等级名称
                grade_name = grades_map.get(customer.grade_id, '')
                
                # 获取客户来源名称
                source_name = customer.customer_source.title if customer.customer_source else ''
                
                # 获取主要联系人
                contacts = getattr(customer, 'public_list_contacts', [])
                primary_contact = contacts[0] if contacts else None
                contact_name = primary_contact.contact_person if primary_contact else ''
                contact_phone = primary_contact.phone if primary_contact else ''
                profile = profiles.get(customer.id)
                dossier_url = (
                    reverse("spider:enterprise_dossier", args=[customer.id])
                    if profile else ""
                )
                
                data.append({
                    'id': customer.id,
                    'name': customer.name,
                    'province': customer.province,
                    'city': customer.city,
                    'district': customer.district,
                    'address': customer.address,
                    'grade': grade_name,
                    'grade_id': customer.grade_id,
                    'source': source_name,
                    'content': customer.content[:50] + '...' if customer.content and len(customer.content) > 50 else customer.content,
                    'contact_name': contact_name,
                    'contact_phone': contact_phone,
                    'dossier_completeness': float(profile.completeness) if profile else 0,
                    'dossier_confidence': float(profile.confidence) if profile else 0,
                    'verified_contact_count': (
                        count_unique_public_contacts(contact_rows.get(profile.id, []))
                        if profile else 0
                    ),
                    'business_signal_count': len(signal_keys.get(profile.id, ())) if profile else 0,
                    'enterprise_dossier_url': dossier_url,
                    'dossier_last_refreshed_at': (
                        profile.updated_at.strftime('%Y-%m-%d %H:%M:%S')
                        if profile else ''
                    ),
                    'market': customer.market[:50] + '...' if customer.market and len(customer.market) > 50 else customer.market,
                    'remark': customer.remark[:50] + '...' if customer.remark and len(customer.remark) > 50 else customer.remark,
                    'create_time': customer.create_time.strftime('%Y-%m-%d %H:%M:%S') if customer.create_time else '',
                    'tax_num': customer.tax_num,
                })
            
            return JsonResponse({
                'code': 0,
                'msg': '',
                'count': total_count,
                'data': data
            })
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'获取失败: {str(e)}'})

# 爬虫任务管理视图
class SpiderTaskFormContextMixin:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        task = getattr(self, 'object', None)
        entry_value = self.request.POST.get(
            'spider_keywords',
            task.spider_keywords if task else '',
        )
        entries = [
            item.strip()
            for item in str(entry_value or '').replace('，', ',').split(',')
            if item.strip()
        ]
        requested_mode = self.request.POST.get('entry_mode')
        if requested_mode in {'website', 'keyword'}:
            entry_mode = requested_mode
        else:
            entry_mode = 'website' if not entries or all(_is_public_url(item) for item in entries) else 'keyword'
        context['spider_entry_mode'] = entry_mode
        context['keyword_source_configured'] = _spider_keyword_source_configured()
        context['legacy_task'] = task
        return context


class SpiderTaskListView(LoginRequiredMixin, ListView):
    """爬虫任务列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = SpiderTask
    template_name = 'customer/spider_task_list.html'
    context_object_name = 'tasks'

class SpiderTaskListDataView(LoginRequiredMixin, View):
    """爬虫任务列表数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        try:
            tasks = SpiderTask.objects.filter(delete_time=0).order_by('-create_time')
            
            # 处理搜索
            search = request.GET.get('search', '')
            if search:
                tasks = tasks.filter(task_name__icontains=search)
            
            # 分页
            page, _ = get_pagination_params(request)
            limit = CommonService.get_page_size(request, 20)
            start = (page - 1) * limit
            end = start + limit
            
            total_count = tasks.count()
            paginated_tasks = tasks[start:end]
            
            data = []
            for task in paginated_tasks:
                data.append({
                    'id': task.id,
                    'task_name': task.task_name,
                    'spider_keywords': task.spider_keywords,
                    'status': task.status,
                    'status_display': task.get_status_display(),
                    'create_time': task.create_time.strftime('%Y-%m-%d %H:%M:%S'),
                    'create_user': task.create_user.username if task.create_user else ''
                })
            
            return JsonResponse({
                'code': 0,
                'msg': '',
                'count': total_count,
                'data': data
            })
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'获取失败: {str(e)}'})

class SpiderTaskCreateView(SpiderTaskFormContextMixin, LoginRequiredMixin, CreateView):
    """创建爬虫任务视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = SpiderTask
    template_name = 'customer/spider_task_form.html'
    fields = ['task_name', 'spider_keywords', 'data_region', 'industry_limit', 'province', 'insured_count', 'contact_phone']
    success_url = reverse_lazy('customer:spider_task_list')

    def form_valid(self, form):
        form.instance.create_user = self.request.user
        self.object = form.save()
        return JsonResponse({'code': 0, 'msg': '任务创建成功', 'data': {'id': self.object.id}})

    def form_invalid(self, form):
        return JsonResponse({'code': 1, 'msg': '任务创建失败', 'errors': form.errors}, status=400)

class SpiderTaskUpdateView(SpiderTaskFormContextMixin, LoginRequiredMixin, UpdateView):
    """编辑爬虫任务视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = SpiderTask
    template_name = 'customer/spider_task_form.html'
    fields = ['task_name', 'spider_keywords', 'data_region', 'industry_limit', 'province', 'insured_count', 'contact_phone']
    success_url = reverse_lazy('customer:spider_task_list')

    def get_queryset(self):
        tasks = super().get_queryset().filter(delete_time=0)
        return tasks if self.request.user.has_perm('spider.change_acquisitiontask') else tasks.filter(create_user=self.request.user)

    def form_valid(self, form):
        self.object = form.save()
        return JsonResponse({'code': 0, 'msg': '任务设置已保存', 'data': {'id': self.object.id}})

    def form_invalid(self, form):
        return JsonResponse({'code': 1, 'msg': '任务设置保存失败', 'errors': form.errors}, status=400)

class SpiderTaskDeleteView(LoginRequiredMixin, DeleteView):
    """删除爬虫任务视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = SpiderTask
    success_url = reverse_lazy('customer:spider_task_list')

class SpiderTaskActionView(LoginRequiredMixin, View):
    """爬虫任务操作视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request, pk):
        try:
            task = SpiderTask.objects.get(id=pk, delete_time=0)
            action = request.POST.get('action')
            
            if action == 'start':
                result = self._run_spider_task(task, request.user)
                task.status = 2
                task.save(update_fields=['status'])
                message = (
                    f"任务执行完成，获取{result['fetched_count']}条，新增{result['saved_count']}条，"
                    f"更新{result.get('updated_count', 0)}条公海客户，跳过{result['skipped_count']}条"
                )
                if result.get('failed_count'):
                    first_failure = (result.get('failures') or [{}])[0]
                    reason = str(first_failure.get('reason') or '').strip()
                    message += f"，官网失败{result['failed_count']}条"
                    if reason:
                        message += f"（{reason[:80]}）"
                return JsonResponse({
                    'code': 0,
                    'msg': message,
                    'data': result
                })
            elif action == 'stop':
                task.status = 2  # 已停止
                task.save(update_fields=['status'])
                return JsonResponse({'code': 0, 'msg': '任务已停止'})
            else:
                return JsonResponse({'code': 1, 'msg': '无效的操作'})
                
        except SpiderTask.DoesNotExist:
            return JsonResponse({'code': 1, 'msg': '任务不存在'})
        except Exception as e:
            if 'task' in locals():
                task.status = 2
                task.save(update_fields=['status'])
            logger.error(f'执行爬虫任务失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})

    def _run_spider_task(self, task, user):
        from apps.spider.spiders.tianyancha_spider import TianyanchaSpider
        from apps.spider.models import Company

        task.status = 1
        task.save(update_fields=['status'])

        keywords = [item.strip() for item in task.spider_keywords.replace('，', ',').split(',') if item.strip()]
        if not keywords:
            raise ValueError('爬虫关键词不能为空')

        saved_count = 0
        updated_count = 0
        skipped_count = 0
        fetched_count = 0
        source = CustomerSource.objects.filter(title='公开数据', delete_time=0).first()
        if not source:
            source = CustomerSource.objects.filter(title='爬虫获客', delete_time=0).first()

        existing_names = set(Customer.objects.filter(delete_time=0).values_list('name', flat=True))
        website_entries = [
            (keyword, _normalize_public_website_url(keyword))
            for keyword in keywords
        ]
        public_urls = [url for _, url in website_entries if url]
        website_failures = []
        for public_url in public_urls:
            try:
                collected = collect_public_website_customer(public_url)
            except Exception as exc:
                logger.warning('官网 URL 采集失败: %s: %s', public_url, exc)
                website_failures.append({
                    'url': public_url,
                    'reason': str(exc).strip() or '无法访问公开网站',
                })
                skipped_count += 1
                continue
            fetched_count += max(collected.get('evidence_count', 0), 1)
            name = (collected.get('name') or '').strip()
            contacts = collected.get('contacts') or []
            contacts = [contact for contact in contacts if _has_contact_channel(contact)]
            if not name or not contacts:
                skipped_count += 1
                website_failures.append({
                    'url': public_url,
                    'reason': '未发现含公开电话或邮箱的业务联系信息',
                })
                continue
            collected = {**collected, 'contacts': contacts}
            profile = collected.get('profile') or {}
            existing_customer = Customer.objects.filter(
                name=name,
                delete_time=0,
            ).first()
            profile_customer_values = _public_profile_customer_values(profile)
            with transaction.atomic():
                if existing_customer is None:
                    customer = Customer.objects.create(
                        name=name,
                        customer_source=source,
                        admin_id=user.id,
                        belong_uid=0,
                        remark='',
                        **profile_customer_values,
                    )
                else:
                    customer = existing_customer
                    changed_fields = []
                    for field_name, value in profile_customer_values.items():
                        if value and not getattr(customer, field_name):
                            setattr(customer, field_name, value)
                            changed_fields.append(field_name)
                    if source and not customer.customer_source_id:
                        customer.customer_source = source
                        changed_fields.append('customer_source')
                    if _is_generated_spider_remark(customer.remark):
                        customer.remark = ''
                        changed_fields.append('remark')
                    if changed_fields:
                        customer.save(update_fields=changed_fields + ['update_time'])
                self._save_public_website_profile(customer, profile, collected)
                self._save_public_website_records(customer, collected.get('records') or {}, collected)
                for index, contact_data in enumerate(contacts):
                    self._save_public_website_contact(
                        customer,
                        contact_data,
                        is_primary=index == 0,
                    )
            if existing_customer is None:
                existing_names.add(name)
                saved_count += 1
            else:
                updated_count += 1

        keywords = [keyword for keyword, url in website_entries if not url]
        if not keywords:
            if saved_count == 0 and updated_count == 0:
                if website_failures:
                    no_contact_reason = '未发现含公开电话或邮箱的业务联系信息'
                    if all(
                        failure['reason'] == no_contact_reason
                        for failure in website_failures
                    ):
                        raise ValueError(
                            '官网 URL 已访问，但未发现可入库的公开联系方式。'
                            '请填写企业官网的联系我们页面 URL，或确认页面公开了有效电话或邮箱'
                        )
                    details = '；'.join(
                        f"{failure['url']}（{failure['reason']}）"
                        for failure in website_failures[:3]
                    )
                    raise ValueError(f'官网 URL 采集失败：{details}')
                raise ValueError(
                    '官网 URL 已访问，但未发现可入库的公开联系方式。'
                    '请填写企业官网的联系我们页面 URL，或确认页面公开了有效电话或邮箱'
                )
            return {
                'saved_count': saved_count,
                'updated_count': updated_count,
                'skipped_count': skipped_count,
                'fetched_count': fetched_count,
                'failed_count': len(website_failures),
                'failures': website_failures,
            }

        spider = TianyanchaSpider()
        if not spider.access_configured:
            raise ValueError(
                '当前任务使用企业关键词搜索。关键词搜索需要先配置天眼查 Cookie、Token 或代理；'
                '如需直接采集公开网站，请将采集入口填写为完整官网 URL'
            )
        max_pages = self._get_task_max_pages(task)
        region = task.data_region or task.province or ''
        industry = task.industry_limit or ''

        for keyword in keywords:
            for page in range(1, max_pages + 1):
                try:
                    companies = spider.search_companies(keyword, page=page, region=region, industry=industry)
                except Exception as e:
                    raise ValueError(str(e))
                if not companies:
                    break

                for company_data in companies:
                    name = (company_data.get('name') or '').strip()
                    if not name:
                        continue
                    fetched_count += 1

                    company_url = company_data.get('tianyancha_url') or ''
                    detail_data = spider.get_company_detail(company_url) if company_url else {}
                    company_data.update({key: value for key, value in detail_data.items() if value})

                    if not self._match_task_filters(task, company_data):
                        skipped_count += 1
                        continue

                    Company.objects.update_or_create(
                        name=name,
                        defaults={key: value for key, value in spider._company_model_data(company_data).items() if key != 'name'}
                    )

                    if name in existing_names:
                        skipped_count += 1
                        continue

                    with transaction.atomic():
                        customer = Customer.objects.create(
                            name=name,
                            customer_source=source,
                            province=region,
                            address=company_data.get('address', '')[:255],
                            admin_id=user.id,
                            belong_uid=0,
                            content=company_data.get('registration_status', ''),
                            market=company_data.get('business_scope', ''),
                            remark='',
                        )
                        self._save_customer_contact(customer, company_data)
                    existing_names.add(name)
                    saved_count += 1

                time.sleep(0.6)

        if saved_count == 0 and skipped_count == 0:
            raise ValueError('未获取到公开数据，请检查关键词、筛选条件或公开数据源访问状态')

        return {
            'saved_count': saved_count,
            'updated_count': updated_count,
            'skipped_count': skipped_count,
            'fetched_count': fetched_count,
            'failed_count': len(website_failures),
            'failures': website_failures,
        }

    def _get_task_max_pages(self, task):
        insured_count = task.insured_count or '不限'
        if insured_count in ['1000-4999', '5000以上']:
            return 3
        if insured_count in ['50-99', '100-999']:
            return 2
        return 1

    def _match_task_filters(self, task, company_data):
        contact_phone = task.contact_phone or '不限'
        phone = company_data.get('phone', '')
        if contact_phone == '有有效手机号' and not phone.startswith('1'):
            return False
        if contact_phone == '有固定电话' and phone.startswith('1'):
            return False
        if contact_phone == '有400/800电话' and not (phone.startswith('400') or phone.startswith('800')):
            return False
        return True

    def _save_customer_contact(self, customer, company_data):
        phone = company_data.get("phone", "")
        email = company_data.get("email", "")
        if not phone and not email:
            return
        Contact.objects.create(
            customer=customer,
            contact_person=company_data.get("legal_person") or customer.name,
            phone=phone,
            email=email or None,
            is_primary=True,
        )

    def _save_public_website_contact(self, customer, contact_data, is_primary=False):
        phone = contact_data.get('phone', '')
        email = contact_data.get('email', '')
        if not phone and not email:
            return
        if customer.contacts.filter(
            phone=phone,
            email=email or None,
            source_url=contact_data.get('source_url', ''),
        ).exists():
            return
        Contact.objects.create(
            customer=customer,
            contact_person=contact_data.get('name') or '',
            phone=phone,
            email=email or None,
            position=contact_data.get('position') or None,
            is_primary=is_primary,
            source_url=contact_data.get('source_url', ''),
            public_purpose=contact_data.get('public_purpose', ''),
            source_verification_status=contact_data.get('verification_status', ''),
        )

    def _save_public_website_profile(self, customer, profile_data, collected):
        from apps.spider.models import EnterpriseProfile

        if not profile_data:
            return None
        profile_fields = {
            field.name
            for field in EnterpriseProfile._meta.fields
            if field.name not in {
                'id', 'customer', 'created_at', 'updated_at',
                'normalized_name', 'normalized_credit_code',
            }
        }
        values = {
            key: value
            for key, value in profile_data.items()
            if key in profile_fields and value not in (None, '')
        }
        values['name'] = (values.get('name') or customer.name)[:255]
        if values.get('establishment_date'):
            try:
                values['establishment_date'] = date.fromisoformat(
                    str(values['establishment_date'])[:10]
                )
            except ValueError:
                values.pop('establishment_date')
        for date_field in ('approval_date',):
            if values.get(date_field):
                try:
                    values[date_field] = date.fromisoformat(
                        str(values[date_field])[:10]
                    )
                except ValueError:
                    values.pop(date_field)
        if values.get('insured_employee_count') not in (None, ''):
            try:
                values['insured_employee_count'] = int(values['insured_employee_count'])
            except (TypeError, ValueError):
                values.pop('insured_employee_count')
        values.setdefault('website', collected.get('source_url', ''))
        values['last_refreshed_at'] = timezone.now()
        profile, _ = EnterpriseProfile.objects.update_or_create(
            customer=customer,
            defaults=values,
        )
        return profile

    def _save_public_website_records(self, customer, records, collected):
        from apps.spider.models import (
            EnterpriseCertificate,
            EnterpriseDigitalProduct,
            EnterpriseFinancing,
            EnterpriseFiling,
            EnterpriseFilingExtraField,
            EnterpriseIPAsset,
            EnterpriseJobPosting,
            EnterpriseKeyPerson,
            EnterpriseNews,
            EnterpriseAppStoreListing,
            EnterpriseAnnualReport,
            EnterpriseLegalRisk,
            EnterprisePatent,
            EnterprisePublicRecord,
            EnterprisePublicChannel,
            EnterpriseRelationship,
            EnterpriseShareholder,
            EnterpriseSoftwareCopyright,
            EnterpriseTender,
            EnterpriseTrademark,
            EnterpriseWebAsset,
            EnterpriseWebsiteResolution,
        )

        profile = getattr(customer, 'enterprise_profile', None)
        if profile is None:
            return

        def parse_date(value):
            match = re.search(r'(\d{4})\D+(\d{1,2})\D+(\d{1,2})', str(value or ''))
            if not match:
                return None
            try:
                return date(*(int(part) for part in match.groups()))
            except ValueError:
                return None

        def parse_int(value):
            match = re.search(r"\d+", str(value or "").replace(',', ''))
            return int(match.group()) if match else None

        def parse_bool(value):
            if value in (None, ''):
                return None
            if isinstance(value, bool):
                return value
            return str(value).strip() not in {'否', '无', '未认证', 'false', '0'}

        def upsert(model, row, identity_fields, defaults):
            source_url = (row.get('source_url') or collected.get('source_url') or '').strip()
            if not source_url:
                return None
            identity = {
                'profile': profile,
                'source_url': source_url,
            }
            for field_name in identity_fields:
                value = row.get(field_name)
                if value not in (None, ''):
                    identity[field_name] = value
            existing = model.objects.filter(**identity).first()
            if existing is None:
                identity_values = {
                    key: value
                    for key, value in identity.items()
                    if key not in {'profile', 'source_url'}
                }
                return model.objects.create(
                    profile=profile,
                    source_url=source_url,
                    **{**identity_values, **defaults},
                )
            changed = []
            for field_name, value in defaults.items():
                if value not in (None, '') and getattr(existing, field_name) != value:
                    setattr(existing, field_name, value)
                    changed.append(field_name)
            if changed:
                existing.save(update_fields=changed + ['updated_at'])
            return existing

        def sync_filing_extra_fields(filing, extra_fields):
            if filing is None or not isinstance(extra_fields, dict):
                return
            for name, value in extra_fields.items():
                name = str(name or '').strip()
                if not name or value in (None, ''):
                    continue
                if isinstance(value, (dict, list)):
                    value = json.dumps(value, ensure_ascii=False, sort_keys=True)
                else:
                    value = str(value)
                EnterpriseFilingExtraField.objects.update_or_create(
                    filing=filing,
                    name=name[:255],
                    defaults={'value': value},
                )

        for row in records.get('shareholders', []):
            ratio = row.get('ownership_ratio')
            try:
                ratio = Decimal(str(ratio).replace('%', '').strip()) if ratio not in (None, '') else None
            except (InvalidOperation, ValueError):
                ratio = None
            upsert(
                EnterpriseShareholder,
                row,
                ('name',),
                {
                    'name': row.get('name', '').strip(),
                    'ownership_ratio': ratio,
                    'subscribed_capital': row.get('subscribed_capital', '').strip(),
                },
            )
        for row in records.get('key_persons', []):
            upsert(
                EnterpriseKeyPerson,
                row,
                ('name', 'position'),
                {'name': row.get('name', '').strip(), 'position': row.get('position', '').strip()},
            )
        for row in records.get('job_postings', []):
            upsert(
                EnterpriseJobPosting,
                row,
                ('title',),
                {field: row.get(field, '').strip() for field in ('title', 'salary', 'education', 'experience', 'location', 'status')},
            )
        for row in records.get('tenders', []):
            amount = row.get('amount')
            try:
                amount = Decimal(str(amount).replace(',', '').strip()) if amount not in (None, '') else None
            except (InvalidOperation, ValueError):
                amount = None
            upsert(
                EnterpriseTender,
                row,
                ('project_name',),
                {
                    'project_name': row.get('project_name', '').strip(),
                    'tender_date': parse_date(row.get('tender_date')),
                    'purchaser': row.get('purchaser', '').strip(),
                    'winning_bidder': row.get('winning_bidder', '').strip(),
                    'amount': amount,
                    'contact_name': row.get('contact_name', '').strip(),
                    'contact_phone': row.get('contact_phone', '').strip(),
                },
            )
        for row in records.get('news', []):
            published_date = parse_date(row.get('published_at'))
            published_at = datetime.combine(published_date, datetime.min.time()) if published_date else None
            if published_at and settings.USE_TZ:
                published_at = timezone.make_aware(published_at)
            upsert(
                EnterpriseNews,
                row,
                ('title',),
                {
                    'title': row.get('title', '').strip(),
                    'published_at': published_at,
                    'sentiment': row.get('sentiment', '').strip(),
                    'risk_tag': row.get('risk_tag', '').strip(),
                },
            )
        for row in records.get('ip_assets', []):
            upsert(
                EnterpriseIPAsset,
                row,
                ('asset_type', 'name'),
                {
                    'asset_type': row.get('asset_type', '').strip() or '其他',
                    'name': row.get('name', '').strip(),
                    'registration_number': row.get('registration_number', '').strip(),
                    'status': row.get('status', '').strip(),
                },
            )
        for row in records.get('filings', []):
            filing = upsert(
                EnterpriseFiling,
                row,
                ('domain', 'filing_number'),
                {
                    'website_name': row.get('website_name', '').strip(),
                    'domain': row.get('domain', '').strip(),
                    'filing_number': row.get('filing_number', '').strip(),
                    'status': row.get('status', '').strip(),
                    'filing_subject': row.get('filing_subject', '').strip(),
                    'subject_type': row.get('subject_type', '').strip(),
                    'responsible_person': row.get('responsible_person', '').strip(),
                    'responsible_phone': row.get('responsible_phone', '').strip(),
                    'responsible_email': row.get('responsible_email', '').strip(),
                    'first_filed_date': parse_date(row.get('first_filed_date')),
                    'review_date': parse_date(row.get('review_date')),
                    'change_date': parse_date(row.get('change_date')),
                    'expiry_date': parse_date(row.get('expiry_date')),
                    'is_current': bool(row.get('is_current', True)),
                    'change_type': row.get('change_type', '').strip(),
                },
            )
            sync_filing_extra_fields(filing, row.get('extra_fields'))
        for row in records.get('website_resolutions', []):
            resolved_at = row.get('resolved_at')
            if resolved_at:
                resolved_at = parse_datetime(str(resolved_at))
            if resolved_at and settings.USE_TZ and timezone.is_naive(resolved_at):
                resolved_at = timezone.make_aware(resolved_at)
            elif resolved_at and not settings.USE_TZ and timezone.is_aware(resolved_at):
                resolved_at = timezone.make_naive(
                    resolved_at,
                    timezone.get_default_timezone(),
                )
            upsert(
                EnterpriseWebsiteResolution,
                row,
                ('domain', 'ip_address'),
                {
                    'domain': row.get('domain', '').strip(),
                    'ip_address': row.get('ip_address', '').strip(),
                    'ip_version': row.get('ip_version', '').strip(),
                    'operator': row.get('operator', '').strip(),
                    'country': row.get('country', '').strip(),
                    'region': row.get('region', '').strip(),
                    'province': row.get('province', '').strip(),
                    'city': row.get('city', '').strip(),
                    'is_current': bool(row.get('is_current', True)),
                    'resolved_at': resolved_at,
                    'extra_fields': row.get('extra_fields') or {},
                },
            )
        for row in records.get('financings', []):
            upsert(
                EnterpriseFinancing,
                row,
                ('round', 'financing_date', 'investor_name'),
                {
                    'round': row.get('round', '').strip(),
                    'financing_date': parse_date(row.get('financing_date')),
                    'amount': row.get('amount', '').strip(),
                    'investor_name': row.get('investor_name', '').strip(),
                },
            )
        for row in records.get('certificates', []):
            upsert(
                EnterpriseCertificate,
                row,
                ('name', 'certificate_number'),
                {
                    'name': row.get('name', '').strip(),
                    'certificate_number': row.get('certificate_number', '').strip(),
                    'valid_from': parse_date(row.get('valid_from')),
                    'valid_until': parse_date(row.get('valid_until')),
                    'status': row.get('status', '').strip(),
                },
            )
        for row in records.get('digital_products', []):
            upsert(
                EnterpriseDigitalProduct,
                row,
                ('product_type', 'name'),
                {
                    'product_type': row.get('product_type', '').strip() or '其他',
                    'name': row.get('name', '').strip(),
                    'public_url': row.get('public_url', '').strip(),
                    'public_account': row.get('public_account', '').strip(),
                    'status': row.get('status', '').strip(),
                },
            )
        for row in records.get('software_copyrights', []):
            upsert(
                EnterpriseSoftwareCopyright,
                row,
                ('registration_number', 'name', 'version'),
                {
                    'name': row.get('name', '').strip(),
                    'short_name': row.get('short_name', '').strip(),
                    'version': row.get('version', '').strip(),
                    'registration_number': row.get('registration_number', '').strip(),
                    'classification_number': row.get('classification_number', '').strip(),
                    'development_date': parse_date(row.get('development_date')),
                    'first_publication_date': parse_date(row.get('first_publication_date')),
                    'approval_date': parse_date(row.get('approval_date')),
                    'copyright_owner': row.get('copyright_owner', '').strip(),
                    'status': row.get('status', '').strip(),
                    'extra_fields': row.get('extra_fields')
                    if isinstance(row.get('extra_fields'), dict)
                    else {},
                },
            )
        for row in records.get('patents', []):
            upsert(
                EnterprisePatent,
                row,
                ('application_number', 'name', 'publication_number'),
                {
                    'name': row.get('name', '').strip(),
                    'patent_type': row.get('patent_type', '').strip(),
                    'application_number': row.get('application_number', '').strip(),
                    'publication_number': row.get('publication_number', '').strip(),
                    'application_date': parse_date(row.get('application_date')),
                    'publication_date': parse_date(row.get('publication_date')),
                    'grant_date': parse_date(row.get('grant_date')),
                    'applicant': row.get('applicant', '').strip(),
                    'inventor': row.get('inventor', '').strip(),
                    'legal_status': row.get('legal_status', '').strip(),
                    'ipc_classification': row.get('ipc_classification', '').strip(),
                    'extra_fields': row.get('extra_fields')
                    if isinstance(row.get('extra_fields'), dict)
                    else {},
                },
            )
        for row in records.get('trademarks', []):
            upsert(
                EnterpriseTrademark,
                row,
                ('application_number', 'registration_number', 'name', 'international_class'),
                {
                    'name': row.get('name', '').strip(),
                    'application_number': row.get('application_number', '').strip(),
                    'registration_number': row.get('registration_number', '').strip(),
                    'international_class': row.get('international_class', '').strip(),
                    'application_date': parse_date(row.get('application_date')),
                    'preliminary_announcement_date': parse_date(row.get('preliminary_announcement_date')),
                    'registration_announcement_date': parse_date(row.get('registration_announcement_date')),
                    'exclusive_right_period': row.get('exclusive_right_period', '').strip(),
                    'applicant': row.get('applicant', '').strip(),
                    'status': row.get('status', '').strip(),
                    'image_url': row.get('image_url', '').strip(),
                    'extra_fields': row.get('extra_fields')
                    if isinstance(row.get('extra_fields'), dict)
                    else {},
                },
            )
        for row in records.get('app_store_listings', []):
            upsert(
                EnterpriseAppStoreListing,
                row,
                ('marketplace', 'package_id', 'name', 'detail_url'),
                {
                    'name': row.get('name', '').strip(),
                    'package_id': row.get('package_id', '').strip(),
                    'platform': row.get('platform', '').strip(),
                    'marketplace': row.get('marketplace', '').strip(),
                    'developer': row.get('developer', '').strip(),
                    'category': row.get('category', '').strip(),
                    'version': row.get('version', '').strip(),
                    'release_date': parse_date(row.get('release_date')),
                    'updated_date': parse_date(row.get('updated_date')),
                    'download_count': row.get('download_count', '').strip(),
                    'rating': row.get('rating', '').strip(),
                    'status': row.get('status', '').strip(),
                    'detail_url': row.get('detail_url', '').strip(),
                    'extra_fields': row.get('extra_fields')
                    if isinstance(row.get('extra_fields'), dict)
                    else {},
                },
            )
        for row in records.get('relationships', []):
            ratio = row.get('ownership_ratio')
            try:
                ratio = Decimal(str(ratio).replace('%', '').strip()) if ratio not in (None, '') else None
            except (InvalidOperation, ValueError):
                ratio = None
            upsert(
                EnterpriseRelationship,
                row,
                ('relationship_type', 'name', 'unified_credit_code'),
                {
                    'relationship_type': row.get('relationship_type', '').strip() or 'other',
                    'name': row.get('name', '').strip(),
                    'unified_credit_code': row.get('unified_credit_code', '').strip(),
                    'legal_person': row.get('legal_person', '').strip(),
                    'ownership_ratio': ratio,
                    'subscribed_capital': row.get('subscribed_capital', '').strip(),
                    'invested_amount': row.get('invested_amount', '').strip(),
                    'status': row.get('status', '').strip(),
                    'address': row.get('address', '').strip(),
                    'extra_fields': row.get('extra_fields') if isinstance(row.get('extra_fields'), dict) else {},
                },
            )
        for row in records.get('annual_reports', []):
            report_year = parse_int(row.get('report_year'))
            if not report_year:
                continue
            upsert(
                EnterpriseAnnualReport,
                row,
                ('report_year',),
                {
                    'report_year': report_year,
                    'report_date': parse_date(row.get('report_date')),
                    'assets': row.get('assets', '').strip(),
                    'liabilities': row.get('liabilities', '').strip(),
                    'revenue': row.get('revenue', '').strip(),
                    'profit': row.get('profit', '').strip(),
                    'tax': row.get('tax', '').strip(),
                    'employee_count': parse_int(row.get('employee_count')),
                    'social_security_count': parse_int(row.get('social_security_count')),
                    'websites': row.get('websites') if isinstance(row.get('websites'), list) else [],
                    'status': row.get('status', '').strip(),
                    'extra_fields': row.get('extra_fields') if isinstance(row.get('extra_fields'), dict) else {},
                },
            )
        for row in records.get('legal_risks', []):
            upsert(
                EnterpriseLegalRisk,
                row,
                ('risk_type', 'title', 'case_number'),
                {
                    'risk_type': row.get('risk_type', '').strip() or 'other',
                    'title': row.get('title', '').strip(),
                    'case_number': row.get('case_number', '').strip(),
                    'court': row.get('court', '').strip(),
                    'filing_date': parse_date(row.get('filing_date')),
                    'decision_date': parse_date(row.get('decision_date')),
                    'amount': row.get('amount', '').strip(),
                    'subject': row.get('subject', '').strip(),
                    'status': row.get('status', '').strip(),
                    'content': row.get('content', '').strip(),
                    'extra_fields': row.get('extra_fields') if isinstance(row.get('extra_fields'), dict) else {},
                },
            )
        for row in records.get('web_assets', []):
            upsert(
                EnterpriseWebAsset,
                row,
                ('asset_type', 'name', 'domain', 'endpoint'),
                {
                    'asset_type': row.get('asset_type', '').strip() or 'other',
                    'name': row.get('name', '').strip(),
                    'domain': row.get('domain', '').strip(),
                    'url': row.get('url', '').strip(),
                    'endpoint': row.get('endpoint', '').strip(),
                    'provider': row.get('provider', '').strip(),
                    'operator': row.get('operator', '').strip(),
                    'asn': row.get('asn', '').strip(),
                    'certificate_issuer': row.get('certificate_issuer', '').strip(),
                    'valid_from': parse_date(row.get('valid_from')),
                    'valid_until': parse_date(row.get('valid_until')),
                    'technology': row.get('technology', '').strip(),
                    'status': row.get('status', '').strip(),
                    'extra_fields': row.get('extra_fields') if isinstance(row.get('extra_fields'), dict) else {},
                },
            )
        for row in records.get('public_channels', []):
            upsert(
                EnterprisePublicChannel,
                row,
                ('channel_type', 'platform', 'name', 'account_id', 'url'),
                {
                    'channel_type': row.get('channel_type', '').strip() or 'other',
                    'platform': row.get('platform', '').strip(),
                    'name': row.get('name', '').strip(),
                    'account_id': row.get('account_id', '').strip(),
                    'url': row.get('url', '').strip(),
                    'followers': row.get('followers', '').strip(),
                    'verified': parse_bool(row.get('verified')),
                    'status': row.get('status', '').strip(),
                    'extra_fields': row.get('extra_fields') if isinstance(row.get('extra_fields'), dict) else {},
                },
            )
        for row in records.get('public_records', []):
            upsert(
                EnterprisePublicRecord,
                row,
                ('category', 'title'),
                {
                    'category': row.get('category', '').strip() or 'other',
                    'title': row.get('title', '').strip(),
                    'record_date': parse_date(row.get('record_date')),
                    'status': row.get('status', '').strip(),
                    'amount': row.get('amount', '').strip(),
                    'counterparty': row.get('counterparty', '').strip(),
                    'content': row.get('content', '').strip(),
                    'extra_fields': row.get('extra_fields')
                    if isinstance(row.get('extra_fields'), dict)
                    else {},
                },
            )

# 获取员工列表视图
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
@login_required
def claim_public_customer(request, customer_id):
    """
    认领公海客户
    """
    try:
        # A public customer intentionally sits outside personal visibility.
        # Lock the row so two concurrent claims cannot both succeed.
        with transaction.atomic():
            customer = Customer.objects.select_for_update().get(
                id=customer_id,
                delete_time=0,
            )
            if customer.belong_uid != 0:
                return JsonResponse({'status': 'error', 'msg': '该客户已被认领'})
            customer.belong_uid = request.user.id
            customer.belong_did = getattr(request.user, 'did', 0) or 0
            customer.belong_time = int(timezone.now().timestamp())
            customer.save(update_fields=['belong_uid', 'belong_did', 'belong_time', 'update_time'])
        
        return JsonResponse({'status': 'success', 'msg': '客户认领成功'})
    except Customer.DoesNotExist:
        return JsonResponse({'status': 'error', 'msg': '客户不存在'})
    except Exception as e:
        logger.error(f'认领客户失败: {str(e)}')
        return JsonResponse({'status': 'error', 'msg': f'认领失败: {str(e)}'})

# 客户移入废弃列表视图
@login_required
def discard_customer(request, customer_id):
    """
    将客户移入废弃列表
    """
    try:
        customer = get_scoped_customer(request.user, id=customer_id)
        
        # 将客户移入废弃列表：
        # 1. 设置discard_time为当前时间戳
        # 2. 保留其他信息
        customer.discard_time = int(timezone.now().timestamp())
        customer.save()
        
        return JsonResponse({'status': 'success', 'msg': '客户已成功移入废弃列表'})
    except Customer.DoesNotExist:
        return JsonResponse({'status': 'error', 'msg': '客户不存在'})
    except Exception as e:
        logger.error(f'移入废弃列表失败: {str(e)}')
        return JsonResponse({'status': 'error', 'msg': f'操作失败: {str(e)}'})

# 废弃客户恢复视图
@login_required
def restore_customer(request, customer_id):
    """
    将废弃客户恢复至公海
    """
    try:
        customer = get_scoped_customer(request.user, id=customer_id)
        
        # 将废弃客户恢复至公海：
        # 1. 清除discard_time
        # 2. 清除归属人ID和部门ID（恢复到公海）
        customer.discard_time = 0
        customer.belong_uid = 0
        customer.belong_did = 0
        customer.save()
        
        return JsonResponse({'status': 'success', 'msg': '客户已成功恢复至公海'})
    except Customer.DoesNotExist:
        return JsonResponse({'status': 'error', 'msg': '客户不存在'})
    except Exception as e:
        logger.error(f'恢复客户失败: {str(e)}')
        return JsonResponse({'status': 'error', 'msg': f'操作失败: {str(e)}'})


@login_required
@require_POST
def permanently_delete_customer(request, customer_id):
    """Permanently delete one discarded customer after explicit confirmation."""
    if not (
        getattr(request.user, 'is_superuser', False)
        or request.user.has_perm('user.permanently_delete_customer')
    ):
        return JsonResponse({'status': 'error', 'msg': '没有彻底删除客户的权限'}, status=403)

    try:
        with transaction.atomic():
            customer = Customer.objects.select_for_update().filter(
                pk=customer_id,
                delete_time=0,
                discard_time__gt=0,
            ).first()
            if not customer:
                return JsonResponse(
                    {'status': 'error', 'msg': '只能彻底删除未被删除的废弃客户'},
                    status=404,
                )

            confirm_name = str(request.POST.get('confirm_name', '')).strip()
            if confirm_name != customer.name:
                return JsonResponse(
                    {'status': 'error', 'msg': '客户名称确认不匹配，未执行删除'},
                    status=400,
                )

            # Legacy modules store customer_id as an integer instead of a real
            # FK. Refuse deletion when those records exist so no orphaned data is
            # left behind; normal FK relations are handled by Django's collector.
            legacy_references = []
            for model in django_apps.get_models():
                if not model._meta.managed or model._meta.db_table == Customer._meta.db_table:
                    continue
                for field in model._meta.concrete_fields:
                    if field.name != 'customer_id' or field.is_relation:
                        continue
                    count = model._base_manager.filter(customer_id=customer.id).count()
                    if count:
                        legacy_references.append(
                            f'{model._meta.verbose_name} {count} 条'
                        )

            if legacy_references:
                return JsonResponse(
                    {
                        'status': 'error',
                        'msg': (
                            '该客户仍存在业务关联，无法彻底删除：'
                            + '、'.join(legacy_references)
                        ),
                    },
                    status=409,
                )

            customer_name = customer.name
            customer.delete()
            SystemLog.objects.create(
                user=request.user,
                log_type='delete',
                module='客户管理',
                action='彻底删除客户',
                content=f'永久删除客户 "{customer_name}"（ID: {customer_id}）',
                ip_address=request.META.get('REMOTE_ADDR', '0.0.0.0'),
                user_agent=request.META.get('HTTP_USER_AGENT', ''),
            )

        return JsonResponse({'status': 'success', 'msg': '客户已彻底删除'})
    except ProtectedError:
        return JsonResponse(
            {'status': 'error', 'msg': '该客户仍被受保护的业务记录引用，无法彻底删除'},
            status=409,
        )
    except Exception as e:
        logger.error(f'彻底删除客户失败: {str(e)}', exc_info=True)
        return JsonResponse({'status': 'error', 'msg': f'彻底删除失败: {str(e)}'}, status=500)

# 废弃客户清理视图
@login_required
def clean_abandoned_customers(request):
    """
    清理过期废弃客户
    """
    try:
        # 获取过期时间（默认90天）
        days = int(request.GET.get('days', 90))
        cutoff_time = int((timezone.now() - timedelta(days=days)).timestamp())
        
        # 清理过期废弃客户：
        # 1. 只清理discard_time大于0且超过过期时间的客户
        # 2. 使用软删除，设置delete_time为当前时间戳
        deleted_count = Customer.objects.filter(
            delete_time=0,
            discard_time__gt=0,
            discard_time__lt=cutoff_time
        ).update(
            delete_time=int(timezone.now().timestamp())
        )
        
        return JsonResponse({'status': 'success', 'msg': f'成功清理{deleted_count}个过期废弃客户'})
    except Exception as e:
        logger.error(f'清理废弃客户失败: {str(e)}')
        return JsonResponse({'status': 'error', 'msg': f'操作失败: {str(e)}'})

# 自动将长期未跟进的客户移入公海
@login_required
def auto_move_to_public_pool(request):
    """
    自动将长期未跟进的客户移入公海
    """
    try:
        # 获取未跟进天数（默认30天）
        days = int(request.GET.get('days', 30))
        cutoff_time = int((timezone.now() - timedelta(days=days)).timestamp())
        
        # 查找符合条件的客户：
        # 1. 非删除状态
        # 2. 有归属人（belong_uid > 0）
        # 3. 最近跟进时间follow_time < cutoff_time
        customers_to_move = Customer.objects.filter(
            delete_time=0,
            belong_uid__gt=0,
            follow_time__lt=cutoff_time,
            discard_time=0
        )
        
        # 记录要移动的客户数量
        move_count = customers_to_move.count()
        
        if move_count > 0:
            # 开始事务
            with transaction.atomic():
                # 批量更新客户信息
                customers_to_move.update(
                    belong_uid=0,  # 移除归属人
                    belong_did=0,  # 移除归属部门
                    share_ids='',  # 清空共享
                    distribute_time=int(timezone.now().timestamp())  # 更新分配时间
                )
                
                # 记录操作日志
                for customer in customers_to_move:
                    SystemLog.objects.create(
                        user=request.user,
                        log_type='update',
                        module='客户管理',
                        action='自动移入公海',
                        content=f'客户 "{customer.name}" 因超过{days}天未跟进，自动移入公海',
                        ip_address=request.META.get('REMOTE_ADDR'),
                        user_agent=request.META.get('HTTP_USER_AGENT')
                    )
        
        return JsonResponse({'status': 'success', 'msg': f'成功将{move_count}个长期未跟进客户移入公海'})
    except Exception as e:
        logger.error(f'自动移入公海失败: {str(e)}')
        return JsonResponse({'status': 'error', 'msg': f'操作失败: {str(e)}'})

# 废弃客户管理视图
class AbandonedCustomerListView(LoginRequiredMixin, ListView):
    """废弃客户列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = Customer
    template_name = 'customer/abandoned_customer_list.html'
    context_object_name = 'customers'

    def get_queryset(self):
        # 废弃客户：discard_time > 0的客户
        return Customer.objects.filter(delete_time=0).exclude(discard_time=0)

class AbandonedCustomerListDataView(LoginRequiredMixin, View):
    """废弃客户列表数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        try:
            queryset = Customer.objects.filter(delete_time=0).exclude(discard_time=0)
            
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
                    'address': customer.address,
                    'discard_time': datetime.fromtimestamp(customer.discard_time).strftime('%Y-%m-%d %H:%M:%S') if customer.discard_time > 0 else '',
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

def _order_expiry_settings(
        data, *, order_date, get_channels, current_expiry=None,
        current_days=7, current_channels=None):
    expiry_text = str(data.get('expiry_date') or '').strip()
    expiry_date = parse_date(expiry_text) if 'expiry_date' in data and expiry_text else current_expiry
    if expiry_text and expiry_date is None:
        raise ValueError('到期日期格式错误')
    if expiry_date and expiry_date < order_date:
        raise ValueError('到期日期不能早于订单日期')
    try:
        remind_before_days = int(data.get('remind_before_days', current_days))
    except (TypeError, ValueError) as exc:
        raise ValueError('提前提醒天数必须是整数') from exc
    if not 0 <= remind_before_days <= 365:
        raise ValueError('提前提醒天数必须在 0 至 365 天之间')
    channels = (
        list(dict.fromkeys(get_channels()))
        if 'reminder_channels_present' in data or 'reminder_channels' in data
        else list(current_channels or [])
    )
    if any(channel not in ORDER_REMINDER_CHANNELS for channel in channels):
        raise ValueError('客户提醒方式无效')
    return expiry_date, remind_before_days, channels


# 客户订单管理视图
class CustomerOrderListView(LoginRequiredMixin, ListView):
    """客户订单列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = CustomerOrder
    template_name = 'customer/order/list.html'
    context_object_name = 'orders'

    def get_queryset(self):
        return CustomerOrder.objects.select_related('customer', 'supplier').filter(
            customer__in=customer_scope(self.request.user),
            delete_time=0,
        )

class CustomerOrderListDataView(LoginRequiredMixin, View):
    """客户订单列表数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        try:
            orders = CustomerOrder.objects.filter(
                customer__in=customer_scope(request.user),
                delete_time=0,
            ).select_related('customer', 'supplier').order_by('-create_time')
            
            # 处理搜索
            search = request.GET.get('search', '')
            if search:
                orders = orders.filter(
                    Q(order_number__icontains=search)
                    | Q(customer__name__icontains=search)
                    | Q(supplier__name__icontains=search)
                )
            order_type = request.GET.get('order_type')
            if order_type in dict(CustomerOrder.ORDER_TYPE_CHOICES):
                orders = orders.filter(order_type=order_type)
            status = request.GET.get('status')
            if status in dict(CustomerOrder.STATUS_CHOICES):
                orders = orders.filter(status=status)
            expiry_scope = request.GET.get('expiry_scope')
            now = timezone.now()
            today = timezone.localdate(now) if timezone.is_aware(now) else now.date()
            if expiry_scope == 'expiring_7':
                orders = orders.filter(expiry_date__range=(today, today + timedelta(days=7))).order_by('expiry_date', 'id')
            elif expiry_scope == 'expiring_30':
                orders = orders.filter(expiry_date__range=(today, today + timedelta(days=30))).order_by('expiry_date', 'id')
            elif expiry_scope == 'expired_30':
                orders = orders.filter(expiry_date__range=(today - timedelta(days=30), today - timedelta(days=1))).order_by('-expiry_date', '-id')
            
            # 分页
            page = int(request.GET.get('page', 1))
            limit = CommonService.get_page_size(request, 20)
            start = (page - 1) * limit
            end = start + limit
            
            total_count = orders.count()
            paginated_orders = orders[start:end]
            
            data = []
            for order in paginated_orders:
                data.append({
                    'id': order.id,
                    'order_number': order.order_number,
                    'customer_name': order.customer.name,
                    'supplier_name': order.supplier.name if order.supplier else '',
                    'order_type': order.order_type,
                    'order_type_display': order.get_order_type_display(),
                    'product_name': order.product_name,
                    'amount': str(order.amount),
                    'status': order.status,
                    'status_display': order.get_status_display(),
                    'order_date': order.order_date.strftime('%Y-%m-%d') if order.order_date else '',
                    'expiry_date': order.expiry_date.strftime('%Y-%m-%d') if order.expiry_date else '',
                    'days_remaining': (order.expiry_date - today).days if order.expiry_date else None,
                    'create_time': order.create_time.strftime('%Y-%m-%d %H:%M:%S')
                })
            
            return JsonResponse({
                'code': 0,
                'msg': '',
                'count': total_count,
                'data': data
            })
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'获取失败: {str(e)}'})

class CustomerOrderCreateView(LoginRequiredMixin, View):
    """创建客户订单视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def get(self, request):
        from apps.contract.models import Product, ProductCategory, Supplier

        customers = customer_scope(request.user).order_by('name', 'id')
        customer = None
        if request.GET.get('customer_id'):
            customer = get_object_or_404(customers, pk=request.GET['customer_id'])
        contracts = CustomerContract.objects.filter(customer__in=customers, delete_time=0)
        if customer:
            contracts = contracts.filter(customer=customer)
        return render(request, 'customer/customer_order_form.html', {
            'customer': customer,
            'customers': customers,
            'contracts': contracts,
            'product_categories': ProductCategory.objects.filter(is_active=True).prefetch_related(
                Prefetch('products', queryset=Product.objects.filter(delete_time__isnull=True)),
            ),
            'order_fields': OrderField.objects.filter(is_active=True),
            'default_order_number': f'ORD{timezone.now():%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}',
            'existing_values': {},
            'suppliers': Supplier.objects.filter(is_active=True).order_by('name', 'id'),
            'now': timezone.now(),
        })
    
    def post(self, request):
        try:
            customer_id = request.POST.get('customer_id')
            order_number = request.POST.get('order_number')
            product_name = request.POST.get('product_name')
            amount = request.POST.get('amount')
            order_date = request.POST.get('order_date')
            settlement_status = request.POST.get('settlement_status', 'pending')
            settlement_amount = request.POST.get('settlement_amount', '0')
            settlement_date = request.POST.get('settlement_date') or order_date
            status = request.POST.get('status')
            order_type = request.POST.get('order_type', 'sales')
            supplier_id = request.POST.get('supplier_id')
            contract_id = request.POST.get('contract_id')  # 新增合同关联
            description = request.POST.get('description', '')
            remark = request.POST.get('remark', '')
            
            # 检查必填字段是否为空（包括空字符串的情况）
            required_fields = [
                ('customer_id', customer_id),
                ('order_number', order_number),
                ('product_name', product_name),
                ('amount', amount),
                ('order_date', order_date),
                ('status', status)
            ]
            
            missing_fields = []
            for field_name, field_value in required_fields:
                if not field_value or str(field_value).strip() == '':
                    missing_fields.append(field_name)
            
            if missing_fields:
                return JsonResponse({'status': 'error', 'message': f'必填字段不能为空: {", ".join(missing_fields)}'})

            if order_type not in dict(CustomerOrder.ORDER_TYPE_CHOICES):
                return JsonResponse({'status': 'error', 'message': '订单类型无效'})

            if status not in dict(CustomerOrder.STATUS_CHOICES):
                return JsonResponse({'status': 'error', 'message': '订单状态无效'})

            supplier = None
            if order_type == 'purchase':
                from apps.contract.models import Supplier

                supplier = Supplier.objects.filter(id=supplier_id, is_active=True).first()
                if not supplier:
                    return JsonResponse({'status': 'error', 'message': '采购订单必须选择有效供应商'})
            
            customer = get_scoped_customer(request.user, id=customer_id)
            parsed_order_date = parse_date(order_date)
            if parsed_order_date is None:
                return JsonResponse({'status': 'error', 'message': '订单日期格式错误'})
            try:
                amount_field = CustomerOrder._meta.get_field('amount')
                order_amount = amount_field.clean(amount, None)
                initial_settlement = amount_field.clean(settlement_amount or '0', None)
            except (ValidationError, InvalidOperation, TypeError, ValueError):
                return JsonResponse({'status': 'error', 'message': '订单及收付款金额必须为有效金额，最多两位小数且不超过13位整数'})
            if order_amount <= 0:
                return JsonResponse({'status': 'error', 'message': '订单金额必须大于0'})
            valid_settlement_statuses = {'pending', 'partial', 'settled'}
            if settlement_status not in valid_settlement_statuses:
                return JsonResponse({'status': 'error', 'message': '初始收付款状态无效'})
            if settlement_status == 'pending':
                if initial_settlement != 0:
                    return JsonResponse({'status': 'error', 'message': '未收付款状态的金额必须为0'})
            elif settlement_status == 'settled':
                initial_settlement = order_amount
            elif initial_settlement <= 0 or initial_settlement >= order_amount:
                return JsonResponse({'status': 'error', 'message': '部分收付款金额必须大于0且小于订单金额'})
            parsed_settlement_date = parse_date(settlement_date)
            if parsed_settlement_date is None:
                return JsonResponse({'status': 'error', 'message': '收付款日期格式错误'})
            if initial_settlement > 0 and status == 'cancelled':
                return JsonResponse({'status': 'error', 'message': '已取消订单不能登记初始收付款'})
            expiry_date, remind_before_days, reminder_channels = _order_expiry_settings(
                request.POST,
                order_date=parsed_order_date,
                get_channels=lambda: request.POST.getlist('reminder_channels'),
            )
            
            # 获取关联合同（如果选择了）
            contract = None
            if contract_id:
                try:
                    contract = customer.contracts.get(id=contract_id, delete_time=0)
                except CustomerContract.DoesNotExist:
                    return JsonResponse({'status': 'error', 'message': '所选合同不属于当前客户或已删除'})
            
            # 订单和自动账款必须同时成功，不能留下未同步订单。
            from apps.finance.services import FinanceLinkageService

            with transaction.atomic():
                order = CustomerOrder.objects.create(
                    customer=customer,
                    contract=contract,
                    supplier=supplier,
                    order_number=order_number,
                    order_type=order_type,
                    product_name=product_name,
                    amount=order_amount,
                    order_date=parsed_order_date,
                    expiry_date=expiry_date,
                    remind_before_days=remind_before_days,
                    reminder_channels=reminder_channels,
                    status=status,
                    description=description,
                    remark=remark,
                    create_user=request.user
                )
                FinanceLinkageService.ensure_customer_order_account(order)
                if initial_settlement > 0:
                    settlement_remark = '订单创建时登记的初始收付款'
                    if order_type == 'sales':
                        from apps.finance.services import IncomeService

                        IncomeService.create_income({
                            'order_id': order.id,
                            'amount': initial_settlement,
                            'income_date': parsed_settlement_date,
                            'remark': settlement_remark,
                        })
                    else:
                        from apps.finance.services import PaymentService

                        PaymentService.create_payment({
                            'order_id': order.id,
                            'amount': initial_settlement,
                            'payment_date': parsed_settlement_date,
                            'remark': settlement_remark,
                        }, request.user)
            
            # 处理自定义字段值
            from apps.customer.models import OrderField
            order_fields = OrderField.objects.filter(is_active=True)
            for field in order_fields:
                field_key = f'custom_field_{field.id}'
                if field_key in request.POST:
                    # 对于复选框类型，值可能是列表
                    if field.field_type == 'checkbox':
                        values = request.POST.getlist(field_key)
                        value = ','.join(values)
                    else:
                        value = request.POST.get(field_key)
                    
                    if value:
                        # 保存自定义字段值
                        CustomerOrderCustomFieldValue.objects.create(
                            order=order,
                            field=field,
                            value=value
                        )
            
            selected_targets = _get_selected_auto_create_targets(
                request,
                'contract',
                'project',
            )
            if selected_targets:
                try:
                    self._auto_generate_related_records(order, request.user, selected_targets)
                except Exception as auto_gen_error:
                    # 记录错误但不影响订单创建
                    logger.error(f"自动生成相关记录失败: {str(auto_gen_error)}")
            
            return JsonResponse({'status': 'success', 'message': '订单添加成功'}, json_dumps_params={'ensure_ascii': False})
            
        except Customer.DoesNotExist:
            return JsonResponse({'status': 'error', 'message': '客户不存在'}, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f"创建客户订单失败: {str(e)}")
            return JsonResponse({'status': 'error', 'message': f'添加失败: {str(e)}'}, json_dumps_params={'ensure_ascii': False})
    
    def _auto_generate_related_records(self, order, user, selected_targets):
        """
        根据用户勾选结果生成与订单相关的记录：合同、项目
        """
        import time
        
        if 'contract' in selected_targets:
            try:
                from apps.customer.models import CustomerContract
                CustomerContract.objects.create(
                    customer_id=order.customer_id,
                    name=f"{order.product_name}合同",
                    contract_number=f"CONT-ORD-{order.order_number}-{int(time.time())}",
                    amount=order.amount,
                    sign_date=order.order_date if order.order_date else None,
                    end_date=None,
                    status='pending',
                    create_user_id=user.id,
                    auto_generated=True,
                )
            except Exception as e:
                logger.error(f"创建合同记录失败: {e}")

        if 'project' in selected_targets:
            try:
                from apps.project.models import Project
                Project.objects.create(
                    name=order.product_name,
                    code=f"PROJ-ORD-{order.order_number}-{int(time.time())}",
                    description=f"订单项目：{order.product_name}",
                    customer_id=order.customer_id,
                    contract=None,
                    budget=order.amount,
                    status=1,
                    priority=2,
                    progress=0,
                    creator=user,
                    auto_generated=True,
                )
            except Exception as e:
                logger.error(f"创建项目记录失败: {e}")

class CustomerOrderUpdateView(LoginRequiredMixin, UpdateView):
    """编辑客户订单视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = CustomerOrder
    template_name = 'customer/order/edit.html'
    fields = [
        'order_type', 'supplier', 'product_name', 'amount', 'order_date',
        'expiry_date', 'remind_before_days', 'status', 'description', 'remark',
    ]
    context_object_name = 'order'
    success_url = reverse_lazy('customer:customer_order_list')

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # Keep older clients that do not know about order types editable.
        form.fields['order_type'].required = False
        form.fields['order_type'].initial = self.object.order_type
        form.fields['remind_before_days'].required = False
        form.fields['remind_before_days'].initial = self.object.remind_before_days
        return form
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # 添加自定义订单字段到上下文
        from apps.customer.models import OrderField
        context['order_fields'] = OrderField.objects.filter(is_active=True)
        # 获取现有的自定义字段值
        context['custom_field_values'] = {}
        for custom_value in self.object.custom_fields.all():
            context['custom_field_values'][custom_value.field_id] = custom_value.value
        from apps.contract.models import Supplier
        context['suppliers'] = Supplier.objects.filter(is_active=True).order_by('name', 'id')
        return context
    
    def form_valid(self, form):
        stored_order = CustomerOrder.objects.only(
            'order_type', 'expiry_date', 'remind_before_days', 'reminder_channels'
        ).get(pk=self.object.pk)
        try:
            expiry_date, remind_before_days, reminder_channels = _order_expiry_settings(
                self.request.POST,
                order_date=form.cleaned_data['order_date'],
                get_channels=lambda: self.request.POST.getlist('reminder_channels'),
                current_expiry=stored_order.expiry_date,
                current_days=stored_order.remind_before_days,
                current_channels=stored_order.reminder_channels,
            )
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        form.instance.expiry_date = expiry_date
        form.instance.remind_before_days = remind_before_days
        form.instance.reminder_channels = reminder_channels
        order_type = form.cleaned_data.get('order_type') or self.object.order_type
        supplier = form.cleaned_data.get('supplier')
        if 'supplier' not in self.request.POST:
            supplier = self.object.supplier
        form.cleaned_data['order_type'] = order_type
        form.cleaned_data['supplier'] = supplier
        form.instance.order_type = order_type
        form.instance.supplier = supplier
        if order_type == 'purchase' and not supplier:
            form.add_error('supplier', '采购订单必须选择供应商')
            return self.form_invalid(form)
        previous_type = stored_order.order_type
        if previous_type != order_type:
            from apps.finance.models import AccountsPayable, AccountsReceivable

            if (
                    order_type == 'purchase'
                and AccountsReceivable.objects.filter(order_id=self.object.id).exclude(received_amount=0).exists()
            ):
                form.add_error('order_type', '订单已有收款记录，不能改为采购订单')
                return self.form_invalid(form)
            if (
                    order_type == 'sales'
                and AccountsPayable.objects.filter(order_id=self.object.id).exclude(paid_amount=0).exists()
            ):
                form.add_error('order_type', '订单已有付款记录，不能改为销售订单')
                return self.form_invalid(form)
        if order_type == 'sales':
            form.instance.supplier = None
        try:
            with transaction.atomic():
                self.object = form.save()
                from apps.finance.services import FinanceLinkageService

                FinanceLinkageService.ensure_customer_order_account(self.object)
                self._replace_custom_field_values()
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)

        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'status': 'success',
                'message': '订单已保存',
                'data': {'id': self.object.id},
            })
        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form):
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            errors = [
                message
                for messages in form.errors.values()
                for message in messages
            ]
            return JsonResponse({
                'status': 'error',
                'message': errors[0] if errors else '订单信息校验失败',
                'errors': form.errors,
            }, status=400)
        return super().form_invalid(form)

    def _replace_custom_field_values(self):
        order_fields = OrderField.objects.filter(is_active=True)
        self.object.custom_fields.all().delete()
        for field in order_fields:
            field_key = f'custom_field_{field.id}'
            if field_key in self.request.POST:
                if field.field_type == 'checkbox':
                    values = self.request.POST.getlist(field_key)
                    value = ','.join(values)
                else:
                    value = self.request.POST.get(field_key)
                if value:
                    CustomerOrderCustomFieldValue.objects.create(
                        order=self.object,
                        field=field,
                        value=value
                    )

class CustomerOrderDeleteView(LoginRequiredMixin, DeleteView):
    """删除客户订单视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = CustomerOrder
    success_url = reverse_lazy('customer:customer_order_list')


class CustomerOrderDetailView(LoginRequiredMixin, DetailView):
    """订单详情视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = CustomerOrder
    template_name = 'customer/order/detail.html'
    context_object_name = 'order'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.object.order_type == 'purchase':
            from apps.finance.models import AccountsPayable

            context['finance_account'] = AccountsPayable.objects.filter(
                order_id=self.object.id
            ).first()
            context['finance_account_type'] = 'payable'
        else:
            from apps.finance.models import AccountsReceivable

            context['finance_account'] = AccountsReceivable.objects.filter(
                order_id=self.object.id
            ).first()
            context['finance_account_type'] = 'receivable'
        context['expiry_reminders'] = self.object.expiry_reminders.all()[:20]
        return context


class CustomerOrderPaymentView(LoginRequiredMixin, View):
    """订单收款/付款视图，按订单类型写入对应财务记录。"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request, pk):
        try:
            # 获取订单对象
            order = get_object_or_404(
                CustomerOrder,
                pk=pk,
                customer__in=customer_scope(request.user),
                delete_time=0,
            )
            
            # 获取请求数据
            amount = request.POST.get('amount')
            payment_method = request.POST.get('payment_method')
            payment_date = request.POST.get('payment_date')
            remark = request.POST.get('remark')
            
            # 基本验证
            if not amount:
                return JsonResponse({'status': 'error', 'message': '收款金额不能为空'})
            
            try:
                amount = Decimal(str(amount))
                if amount <= 0:
                    return JsonResponse({'status': 'error', 'message': '金额必须大于0'})
            except (InvalidOperation, ValueError):
                return JsonResponse({'status': 'error', 'message': '金额格式不正确'})
            
            if not payment_method:
                return JsonResponse({'status': 'error', 'message': '请选择付款方式'})
            
            if not payment_date:
                return JsonResponse({'status': 'error', 'message': '请选择收款日期'})
            
            with transaction.atomic():
                payment_date_value = parse_datetime(payment_date)
                if payment_date_value is None:
                    try:
                        payment_date_value = datetime.strptime(payment_date, '%Y-%m-%d')
                    except ValueError:
                        return JsonResponse({'status': 'error', 'message': '日期格式不正确'})
                finance_remark = f'收付款方式：{payment_method}'
                if remark:
                    finance_remark += f'；{remark}'
                if order.order_type == 'purchase':
                    from apps.finance.services import PaymentService

                    PaymentService.create_payment({
                        'order_id': order.id,
                        'customer_id': order.customer_id,
                        'amount': amount,
                        'payment_date': payment_date_value,
                        'remark': finance_remark,
                    }, request.user)
                    message = '付款操作成功'
                else:
                    from apps.finance.services import IncomeService

                    IncomeService.create_income({
                        'order_id': order.id,
                        'amount': amount,
                        'income_date': payment_date_value,
                        'remark': finance_remark,
                    })
                    message = '收款操作成功'
            return JsonResponse({'status': 'success', 'message': message})
        except ValueError as exc:
            return JsonResponse({'status': 'error', 'message': str(exc)})
        except Exception as e:
            logger.error(f"订单收款失败 (订单ID: {pk}): {str(e)}")
            return JsonResponse({'status': 'error', 'message': '收款操作失败，请稍后重试'})


class CustomerOrderBatchDeleteView(LoginRequiredMixin, View):
    """批量删除订单视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def post(self, request):
        try:
            data = json.loads(request.body)
            ids = data.get('ids', [])
            if not ids:
                return JsonResponse({'status': 'error', 'message': '请选择要删除的订单'})
            
            requested_ids = {int(value) for value in ids if str(value).isdigit()}
            orders = CustomerOrder.objects.filter(
                id__in=requested_ids,
                customer__in=customer_scope(request.user),
            )
            if len(requested_ids) != orders.count():
                return JsonResponse({'status': 'error', 'message': '订单不存在或无权操作'}, status=404)
            orders.delete()
            return JsonResponse({'status': 'success', 'message': f'成功删除{len(ids)}个订单'})
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': '无效的请求数据'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})


class CustomerOrderBatchImportView(LoginRequiredMixin, View):
    """导入订单基础字段；每一行独立校验和提交，避免整批数据丢失。"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    max_file_size = 5 * 1024 * 1024
    max_rows = 1000
    required_headers = {'order_number', 'customer_name', 'product_name', 'amount', 'order_date'}

    def post(self, request):
        upload = request.FILES.get('file')
        if not upload:
            return JsonResponse({'status': 'error', 'message': '请选择 CSV 文件'}, status=400)
        if upload.size > self.max_file_size:
            return JsonResponse({'status': 'error', 'message': '文件不能超过 5 MB'}, status=400)
        try:
            reader = csv.DictReader(io.StringIO(upload.read().decode('utf-8-sig')))
            headers = {str(header or '').strip() for header in (reader.fieldnames or [])}
            if not self.required_headers.issubset(headers):
                missing = ', '.join(sorted(self.required_headers - headers))
                return JsonResponse({'status': 'error', 'message': f'缺少必需列：{missing}'}, status=400)
            rows = list(reader)
        except (UnicodeDecodeError, csv.Error):
            return JsonResponse({'status': 'error', 'message': '文件格式错误，请使用 UTF-8 编码的 CSV'}, status=400)
        if len(rows) > self.max_rows:
            return JsonResponse({'status': 'error', 'message': f'单次最多导入 {self.max_rows} 行'}, status=400)

        from apps.contract.models import Supplier
        imported = 0
        errors = []
        visible_customers = customer_scope(request.user)
        for row_number, row in enumerate(rows, start=2):
            row = {str(key or '').strip(): str(value or '').strip() for key, value in row.items()}
            try:
                order_number = row.get('order_number', '')
                if not order_number or len(order_number) > 100:
                    raise ValueError('订单编号不能为空且不能超过100个字符')
                if CustomerOrder.objects.filter(order_number=order_number).exists():
                    raise ValueError('订单编号已存在')
                matches = visible_customers.filter(name=row.get('customer_name', ''))
                if not row.get('customer_name') or matches.count() != 1:
                    raise ValueError('客户名称不存在或不唯一，请检查客户可见范围')
                customer = matches.first()
                order_type = row.get('order_type') or 'sales'
                status = row.get('status') or 'pending'
                if order_type not in dict(CustomerOrder.ORDER_TYPE_CHOICES):
                    raise ValueError('订单类型无效')
                if status not in dict(CustomerOrder.STATUS_CHOICES):
                    raise ValueError('订单状态无效')
                product_name = row.get('product_name', '')
                if not product_name or len(product_name) > 255:
                    raise ValueError('产品名称不能为空且不能超过255个字符')
                amount = Decimal(row.get('amount', ''))
                if not amount.is_finite() or amount < 0:
                    raise ValueError('订单金额必须是非负数')
                order_date = parse_date(row.get('order_date', ''))
                if not order_date:
                    raise ValueError('订单日期格式错误，请使用 YYYY-MM-DD')
                expiry_text = row.get('expiry_date', '')
                expiry_date = parse_date(expiry_text) if expiry_text else None
                if expiry_text and expiry_date is None:
                    raise ValueError('到期日期格式错误，请使用 YYYY-MM-DD')
                if expiry_date and expiry_date < order_date:
                    raise ValueError('到期日期不能早于订单日期')
                remind_days = int(row.get('remind_before_days') or 7)
                if not 0 <= remind_days <= 365:
                    raise ValueError('提前提醒天数必须在 0 至 365 天之间')
                supplier = None
                if order_type == 'purchase':
                    supplier_name = row.get('supplier_name', '')
                    suppliers = Supplier.objects.filter(name=supplier_name, is_active=True)
                    if not supplier_name or suppliers.count() != 1:
                        raise ValueError('采购订单的供应商名称不存在或不唯一')
                    supplier = suppliers.first()

                with transaction.atomic():
                    order = CustomerOrder.objects.create(
                        customer=customer,
                        supplier=supplier,
                        order_number=order_number,
                        order_type=order_type,
                        product_name=product_name,
                        amount=amount,
                        order_date=order_date,
                        expiry_date=expiry_date,
                        remind_before_days=remind_days,
                        reminder_channels=[],
                        status=status,
                        description=row.get('description', ''),
                        remark=row.get('remark', ''),
                        create_user=request.user,
                    )
                imported += 1
            except (ValueError, InvalidOperation) as exc:
                errors.append({'row': row_number, 'message': str(exc)})
            except Exception as exc:
                logger.exception('客户订单导入失败，第 %s 行', row_number)
                errors.append({'row': row_number, 'message': '数据保存失败，请检查关联信息'})

        return JsonResponse({
            'status': 'success',
            'message': f'导入完成：成功 {imported} 行，失败 {len(errors)} 行',
            'imported': imported,
            'failed': len(errors),
            'errors': errors,
        })

# 机会线索管理视图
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
        from .models import CallRecord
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
def _get_pandas():
    try:
        import pandas as pd
        return pd
    except ImportError as exc:
        raise RuntimeError('客户导入功能需要安装 pandas，请先安装项目依赖后再上传 Excel 文件') from exc

def _get_customer_import_field_definitions(custom_fields=None):
    if custom_fields is None:
        custom_fields = CustomerField.objects.filter(
            status=True,
            delete_time=0
        ).order_by('sort', 'id')

    fields = [
        {'key': 'name', 'label': '客户名称', 'required': True, 'type': 'text'},
        {'key': 'contact_person', 'label': '联系人', 'required': True, 'type': 'text'},
        {'key': 'phone', 'label': '联系电话', 'required': True, 'type': 'text'},
        {'key': 'email', 'label': '邮箱', 'required': False, 'type': 'text'},
        {'key': 'customer_source', 'label': '客户来源', 'required': False, 'type': 'system'},
        {'key': 'grade_id', 'label': '客户等级', 'required': False, 'type': 'system'},
        {'key': 'services_id', 'label': '客户意向', 'required': False, 'type': 'system'},
        {'key': 'province', 'label': '省份', 'required': False, 'type': 'text'},
        {'key': 'city', 'label': '城市', 'required': False, 'type': 'text'},
        {'key': 'district', 'label': '区县', 'required': False, 'type': 'text'},
        {'key': 'town', 'label': '乡镇街道', 'required': False, 'type': 'text'},
        {'key': 'address', 'label': '地址', 'required': False, 'type': 'text'},
        {'key': 'content', 'label': '客户描述', 'required': False, 'type': 'textarea'},
        {'key': 'market', 'label': '主要经营业务', 'required': False, 'type': 'textarea'},
        {'key': 'remark', 'label': '备注信息', 'required': False, 'type': 'textarea'},
        {'key': 'tax_bank', 'label': '开户银行', 'required': False, 'type': 'text'},
        {'key': 'tax_banksn', 'label': '银行账号', 'required': False, 'type': 'text'},
        {'key': 'tax_num', 'label': '纳税人识别号', 'required': False, 'type': 'text'},
        {'key': 'tax_mobile', 'label': '税务联系电话', 'required': False, 'type': 'text'},
        {'key': 'tax_address', 'label': '税务地址', 'required': False, 'type': 'text'},
    ]

    for field in custom_fields:
        fields.append({
            'key': f'custom_{field.id}',
            'label': field.name,
            'required': bool(field.is_required),
            'type': field.field_type,
            'field_id': field.id,
            'field_name': field.field_name,
            'options': field.options or '',
            'is_unique': bool(field.is_unique),
        })

    return fields


def _normalize_import_header(value):
    text = '' if value is None else str(value).strip()
    return text.replace('*', '').replace('（必填）', '').replace('(必填)', '').strip()


def _normalize_import_value(value):
    pd = _get_pandas()
    if pd.isna(value):
        return ''
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M:%S') if value.time() else value.strftime('%Y-%m-%d')
    text = str(value).strip()
    if text.lower() == 'nan':
        return ''
    if text.endswith('.0'):
        try:
            return str(int(float(text)))
        except (TypeError, ValueError):
            pass
    return text


def _parse_mapping_index(column_index):
    if column_index in ('', None, 'undefined', 'null'):
        return None
    try:
        column_index = int(column_index)
    except (TypeError, ValueError):
        return None
    return column_index if column_index >= 0 else None


def _get_custom_field_options(field):
    if not field.options:
        return []
    return [option.strip() for option in field.options.replace(',', '\n').split('\n') if option.strip()]


def _convert_customer_custom_field_value(field, value):
    value = _normalize_import_value(value)
    if not value:
        return ''

    if field.field_type == 'checkbox':
        if value.lower() in ('1', 'true', 'yes', 'y', 'on', '是', '有', '选中'):
            return '1'
        if value.lower() in ('0', 'false', 'no', 'n', 'off', '否', '无', '未选中'):
            return '0'
        return value

    if field.field_type == 'number':
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f'{field.name}必须是数字')
        return str(int(number)) if number.is_integer() else str(number)

    if field.field_type in ('select', 'radio'):
        options = _get_custom_field_options(field)
        if options and value not in options:
            raise ValueError(f'{field.name}必须是以下选项之一: {"、".join(options)}')

    return value


def _find_customer_source(value):
    value = _normalize_import_value(value)
    if not value:
        return None
    queryset = CustomerSource.objects.filter(status=1, delete_time=0)
    if value.isdigit():
        source = queryset.filter(id=int(value)).first()
        if source:
            return source
    return queryset.filter(title=value).first()


def _find_customer_grade_id(value):
    value = _normalize_import_value(value)
    if not value:
        return 0
    queryset = CustomerGrade.objects.filter(status=1, delete_time=0)
    if value.isdigit():
        grade = queryset.filter(id=int(value)).first()
        return grade.id if grade else 0
    grade = queryset.filter(title=value).first()
    return grade.id if grade else 0


def _find_customer_intent_id(value):
    value = _normalize_import_value(value)
    if not value:
        return 0
    queryset = CustomerIntent.objects.filter(status=1, delete_time=0)
    if value.isdigit():
        intent = queryset.filter(id=int(value)).first()
        return intent.id if intent else 0
    intent = queryset.filter(name=value).first()
    return intent.id if intent else 0


@login_required
def download_template(request):
    """下载客户导入模板"""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.comments import Comment
        
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "客户导入模板"
        fields = _get_customer_import_field_definitions()
        headers = [f"{field['label']}*" if field['required'] else field['label'] for field in fields]
        
        for col, header in enumerate(headers, 1):
            field = fields[col - 1]
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(
                start_color="C00000" if field['required'] else "366092",
                end_color="C00000" if field['required'] else "366092",
                fill_type="solid"
            )
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if field.get('options'):
                cell.comment = Comment(f"可选值：{field['options']}", "dtcall")
        
        for col in range(1, len(headers) + 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 18
        
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename="customer_import_template.xlsx"'
        
        wb.save(response)
        return response
        
    except Exception as e:
        logger.error(f'下载模板失败: {str(e)}')
        return JsonResponse({'code': 1, 'msg': f'下载模板失败: {str(e)}'})

@login_required
def upload_import_file(request):
    """上传导入文件"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '请求方法错误'})
    
    try:
        if 'file' not in request.FILES:
            return JsonResponse({'code': 1, 'msg': '请选择要上传的文件'})
        
        file = request.FILES['file']
        
        # 验证文件类型
        if not file.name.endswith(('.xlsx', '.xls')):
            return JsonResponse({'code': 1, 'msg': '请上传Excel文件(.xlsx或.xls格式)'})
        
        # 验证文件大小
        if file.size > 10 * 1024 * 1024:  # 10MB
            return JsonResponse({'code': 1, 'msg': '文件大小不能超过10MB'})
        
        # 保存临时文件
        file_id = str(uuid.uuid4())
        temp_dir = os.path.join(settings.MEDIA_ROOT, 'temp', 'import')
        os.makedirs(temp_dir, exist_ok=True)
        
        file_path = os.path.join(temp_dir, f'{file_id}{os.path.splitext(file.name)[1].lower()}')
        with open(file_path, 'wb') as f:
            for chunk in file.chunks():
                f.write(chunk)
        
        # 读取Excel文件获取表头
        try:
            pd = _get_pandas()
            df = pd.read_excel(file_path, nrows=0, dtype=object)  # 只读取表头
            headers = df.columns.tolist()
        except Exception as e:
            try:
                os.remove(file_path)
            except OSError:
                pass
            return JsonResponse({'code': 1, 'msg': f'文件格式错误: {str(e)}'})
        
        # 缓存文件信息
        cache_key = f'import_file_{file_id}'
        cache.set(cache_key, {
            'file_path': file_path,
            'headers': headers,
            'upload_time': timezone.now().isoformat()
        }, timeout=3600)  # 1小时过期
        
        return JsonResponse({
            'code': 0,
            'msg': '文件上传成功',
            'data': {
                'file_id': file_id,
                'headers': headers
            }
        })
        
    except Exception as e:
        logger.error(f'上传文件失败: {str(e)}')
        return JsonResponse({'code': 1, 'msg': f'上传文件失败: {str(e)}'})

@login_required
def process_import(request):
    """处理导入数据"""
    if request.method != 'POST':
        return JsonResponse({'code': 1, 'msg': '请求方法错误'})
    
    try:
        file_id = request.POST.get('file_id')
        field_mapping = json.loads(request.POST.get('field_mapping', '{}'))
        
        if not file_id:
            return JsonResponse({'code': 1, 'msg': '文件ID不能为空'})
        
        # 获取文件信息
        cache_key = f'import_file_{file_id}'
        file_info = cache.get(cache_key)
        if not file_info:
            return JsonResponse({'code': 1, 'msg': '文件已过期，请重新上传'})
        
        # 创建导入任务
        task_id = str(uuid.uuid4())
        
        # 异步处理导入（这里简化为同步处理）
        _process_import_data(file_info['file_path'], field_mapping, request.user, task_id)
        
        return JsonResponse({
            'code': 0,
            'msg': '导入任务已创建',
            'data': {'task_id': task_id}
        })
        
    except Exception as e:
        logger.error(f'处理导入失败: {str(e)}')
        return JsonResponse({'code': 1, 'msg': f'处理导入失败: {str(e)}'})

def _process_import_data(file_path, field_mapping, user, task_id):
    """处理导入数据的核心逻辑"""
    progress_key = f'import_progress_{task_id}'
    try:
        cache.set(progress_key, {
            'status': 'processing',
            'percent': 0,
            'message': '开始处理数据...',
            'result': None
        }, timeout=3600)
        
        pd = _get_pandas()
        df = pd.read_excel(file_path, dtype=object)
        total_rows = len(df)
        success_count = 0
        error_count = 0
        errors = []
        headers = list(df.columns)
        header_map = {_normalize_import_header(header): index for index, header in enumerate(headers)}
        import_fields = _get_customer_import_field_definitions()
        custom_fields = {
            field.id: field for field in CustomerField.objects.filter(status=True, delete_time=0)
        }
        default_source = CustomerSource.objects.filter(status=1, delete_time=0).order_by('sort', 'id').first()

        if total_rows == 0:
            cache.set(progress_key, {
                'status': 'completed',
                'percent': 100,
                'message': '导入文件中没有可导入的数据',
                'result': {'total': 0, 'success': 0, 'error': 0, 'errors': []}
            }, timeout=3600)
            try:
                os.remove(file_path)
            except OSError:
                pass
            return {'total': 0, 'success': 0, 'error': 0, 'errors': []}

        normalized_mapping = {}
        for field in import_fields:
            mapped_index = _parse_mapping_index(field_mapping.get(field['key']))
            if mapped_index is None:
                mapped_index = header_map.get(field['label'])
            if mapped_index is None and field.get('field_name'):
                mapped_index = header_map.get(field['field_name'])
            if mapped_index is not None and mapped_index < len(headers):
                normalized_mapping[field['key']] = mapped_index
        
        for index, row in df.iterrows():
            try:
                percent = int((index + 1) / total_rows * 100)
                cache.set(progress_key, {
                    'status': 'processing',
                    'percent': percent,
                    'message': f'正在处理第 {index + 1} 行数据...',
                    'result': None
                }, timeout=3600)
                
                customer_data = {}
                custom_field_values = {}
                for field in import_fields:
                    column_index = normalized_mapping.get(field['key'])
                    if column_index is None:
                        continue
                    value = _normalize_import_value(row.iloc[column_index])
                    if not value:
                        continue
                    if field['key'].startswith('custom_'):
                        field_id = field.get('field_id')
                        custom_field = custom_fields.get(field_id)
                        if custom_field:
                            custom_field_values[field_id] = _convert_customer_custom_field_value(custom_field, value)
                    else:
                        customer_data[field['key']] = value
                
                missing_fields = [field['label'] for field in import_fields if field['required'] and not (custom_field_values.get(field.get('field_id')) if field['key'].startswith('custom_') else customer_data.get(field['key']))]
                if missing_fields:
                    errors.append({'row': index + 2, 'message': f'缺少必填字段: {", ".join(missing_fields)}'})
                    error_count += 1
                    continue
                
                if Customer.objects.filter(name=customer_data['name'], delete_time=0).exists():
                    errors.append({'row': index + 2, 'message': f'客户 "{customer_data["name"]}" 已存在'})
                    error_count += 1
                    continue
                
                duplicate_custom_fields = []
                for field_id, value in custom_field_values.items():
                    custom_field = custom_fields.get(field_id)
                    if custom_field and custom_field.is_unique and value:
                        exists = CustomerCustomFieldValue.objects.filter(
                            field_id=field_id,
                            value=value,
                            customer__delete_time=0
                        ).exists()
                        if exists:
                            duplicate_custom_fields.append(custom_field.name)
                if duplicate_custom_fields:
                    errors.append({'row': index + 2, 'message': f'自定义字段值重复: {", ".join(duplicate_custom_fields)}'})
                    error_count += 1
                    continue
                
                with transaction.atomic():
                    now_timestamp = int(timezone.now().timestamp())
                    customer = Customer.objects.create(
                        name=customer_data.get('name', ''),
                        customer_source=_find_customer_source(customer_data.get('customer_source')) or default_source,
                        grade_id=_find_customer_grade_id(customer_data.get('grade_id')),
                        services_id=_find_customer_intent_id(customer_data.get('services_id')),
                        province=customer_data.get('province', ''),
                        city=customer_data.get('city', ''),
                        district=customer_data.get('district', ''),
                        town=customer_data.get('town', ''),
                        address=customer_data.get('address', ''),
                        content=customer_data.get('content', ''),
                        market=customer_data.get('market', ''),
                        remark=customer_data.get('remark', ''),
                        tax_bank=customer_data.get('tax_bank', ''),
                        tax_banksn=customer_data.get('tax_banksn', ''),
                        tax_num=customer_data.get('tax_num', ''),
                        tax_mobile=customer_data.get('tax_mobile', ''),
                        tax_address=customer_data.get('tax_address', ''),
                        admin_id=user.id,
                        belong_uid=user.id,
                        belong_time=now_timestamp,
                        intent_status=1,
                        delete_time=0
                    )
                    Contact.objects.create(
                        customer=customer,
                        contact_person=customer_data.get('contact_person', ''),
                        phone=customer_data.get('phone', ''),
                        email=customer_data.get('email', ''),
                        is_primary=True
                    )
                    for field_id, value in custom_field_values.items():
                        CustomerCustomFieldValue.objects.update_or_create(
                            customer=customer,
                            field_id=field_id,
                            defaults={'value': value}
                        )
                    
                    success_count += 1
                    
            except Exception as e:
                errors.append({'row': index + 2, 'message': f'导入失败: {str(e)}'})
                error_count += 1
                continue
        
        result = {
            'total': total_rows,
            'success': success_count,
            'error': error_count,
            'errors': errors
        }
        
        cache.set(progress_key, {
            'status': 'completed',
            'percent': 100,
            'message': '导入完成',
            'result': result
        }, timeout=3600)
        
        try:
            os.remove(file_path)
        except OSError:
            pass
        
        return result
        
    except Exception as e:
        logger.error(f'导入数据处理失败: {str(e)}')
        cache.set(progress_key, {
            'status': 'failed',
            'percent': 0,
            'message': f'导入失败: {str(e)}',
            'result': None
        }, timeout=3600)
        return None

@login_required
def import_progress(request):
    """获取导入进度"""
    task_id = request.GET.get('task_id')
    if not task_id:
        return JsonResponse({'code': 1, 'msg': '任务ID不能为空'})
    
    progress_key = f'import_progress_{task_id}'
    progress = cache.get(progress_key)
    
    if not progress:
        return JsonResponse({'code': 1, 'msg': '任务不存在或已过期'})
    
    return JsonResponse({
        'code': 0,
        'msg': '获取进度成功',
        'data': progress
    })
# AI机器人管理

class AIRobotView(LoginRequiredMixin, TemplateView):
    """AI机器人管理页面"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    template_name = 'customer/ai_robot.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'AI机器人管理'
        return context

class AIRobotDataView(LoginRequiredMixin, View):
    """AI机器人数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def get(self, request):
        try:
            robot_data = AIRobotTaskService.get_robot_data()
            return JsonResponse({
                'code': 0,
                'msg': '获取数据成功',
                'count': len(robot_data['robots']),
                'data': robot_data['robots'],
                'statistics': robot_data['statistics'],
                'config': robot_data['config'],
                'validation': robot_data['validation'],
            }, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f'获取AI机器人数据失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'获取数据失败: {str(e)}'})

class AIRobotTaskService:
    """公海客户AI机器人任务服务"""
    ROBOT_CONFIG_KEY = 'customer_public_ai_robot_config'

    DEFAULT_CONFIG = {
        'batch_size': 20,
        'min_score_for_allocation': 60,
        'auto_allocate': False,
    }

    ROBOTS = {
        'classification': {
            'name': '智能客户分类机器人',
            'description': '识别公海客户质量、意向标签与优先级',
        },
        'profile': {
            'name': '智能客户画像机器人',
            'description': '沉淀客户画像、经营线索与维护策略',
        },
        'followup': {
            'name': '智能跟进建议机器人',
            'description': '生成下一步触达建议与跟进优先级',
        },
        'allocation': {
            'name': '智能客户分配机器人',
            'description': '按客户价值与员工负载分配公海客户',
        },
    }

    @classmethod
    def get_config(cls):
        item = SystemConfiguration.objects.filter(
            key=cls.ROBOT_CONFIG_KEY,
            is_active=True
        ).first()
        if not item:
            return cls.DEFAULT_CONFIG.copy()
        try:
            config = json.loads(item.value or '{}')
        except json.JSONDecodeError:
            config = {}
        result = cls.DEFAULT_CONFIG.copy()
        result.update({k: v for k, v in config.items() if k in result})
        return result

    @classmethod
    def save_config(cls, config):
        cleaned = cls.DEFAULT_CONFIG.copy()
        cleaned['batch_size'] = max(1, min(int(config.get('batch_size', cleaned['batch_size'])), 200))
        cleaned['min_score_for_allocation'] = max(0, min(int(config.get('min_score_for_allocation', cleaned['min_score_for_allocation'])), 100))
        cleaned['auto_allocate'] = str(config.get('auto_allocate', '')).lower() in ['1', 'true', 'on', 'yes']
        SystemConfiguration.objects.update_or_create(
            key=cls.ROBOT_CONFIG_KEY,
            defaults={
                'value': json.dumps(cleaned, ensure_ascii=False),
                'description': '客户公海AI机器人运行配置',
                'is_active': True,
            }
        )
        return cleaned

    @classmethod
    def get_public_queryset(cls, limit=None):
        queryset = Customer.objects.filter(
            delete_time=0,
            discard_time=0,
            belong_uid=0
        ).prefetch_related('contacts', 'follow_records').order_by('-ai_score', '-create_time', 'id')
        if limit:
            queryset = queryset[:limit]
        return queryset

    @classmethod
    def get_robot_data(cls):
        total_customers = Customer.objects.filter(delete_time=0).count()
        public_customers = Customer.objects.filter(delete_time=0, discard_time=0, belong_uid=0).count()
        personal_customers = Customer.objects.filter(delete_time=0, belong_uid__gt=0).count()
        abandoned_customers = Customer.objects.filter(delete_time=0, discard_time__gt=0).count()
        analyzed_customers = Customer.objects.filter(delete_time=0, belong_uid=0, ai_score__gt=0).count()
        suggested_customers = Customer.objects.filter(
            delete_time=0,
            belong_uid=0,
            ai_next_followup_suggestion__isnull=False
        ).exclude(ai_next_followup_suggestion='').count()
        recent_logs = SystemLog.objects.filter(
            module='客户公海AI机器人'
        ).order_by('-created_at')[:20]
        last_run_map = {}
        for log in recent_logs:
            for robot_type, meta in cls.ROBOTS.items():
                if meta['name'] in log.action and robot_type not in last_run_map:
                    last_run_map[robot_type] = log.created_at.strftime('%Y-%m-%d %H:%M:%S')

        validation = cls.validate_runtime()
        robots = []
        for robot_type, meta in cls.ROBOTS.items():
            robot_validation = cls.validate_runtime(robot_type)
            robots.append({
                'type': robot_type,
                'name': meta['name'],
                'status': 1 if robot_validation['ready'] else 0,
                'description': meta['description'],
                'active_customers': public_customers,
                'processed_customers': {
                    'classification': analyzed_customers,
                    'profile': suggested_customers,
                    'followup': suggested_customers,
                    'allocation': personal_customers,
                }[robot_type],
                'success_rate': cls._ratio(
                    {
                        'classification': analyzed_customers,
                        'profile': suggested_customers,
                        'followup': suggested_customers,
                        'allocation': personal_customers,
                    }[robot_type],
                    total_customers if robot_type == 'allocation' else public_customers
                ),
                'last_run_time': last_run_map.get(robot_type, '暂无运行'),
                'validation': robot_validation,
                'missing_count': robot_validation['missing_count'],
                'config_summary': robot_validation['config_summary'],
            })
        return {
            'robots': robots,
            'statistics': {
                'total_customers': total_customers,
                'public_customers': public_customers,
                'personal_customers': personal_customers,
                'abandoned_customers': abandoned_customers,
                'analyzed_customers': analyzed_customers,
            },
            'config': cls.get_config(),
            'validation': validation,
        }

    @staticmethod
    def _ratio(value, total):
        if not total:
            return 0
        return round(value / total, 2)

    @classmethod
    def validate_runtime(cls, robot_type=None):
        config = cls.get_config()
        try:
            batch_size = int(config.get('batch_size') or 0)
        except (TypeError, ValueError):
            batch_size = 0
        try:
            min_score = int(config.get('min_score_for_allocation') or 0)
        except (TypeError, ValueError):
            min_score = -1
        public_customers = Customer.objects.filter(delete_time=0, discard_time=0, belong_uid=0).count()
        employees = Admin.objects.filter(is_active=True, status=1).count()
        checks = [
            {
                'name': '公海客户数据',
                'status': public_customers > 0,
                'message': f'当前可处理公海客户 {public_customers} 个' if public_customers else '暂无可处理公海客户',
            },
            {
                'name': '单次处理数量',
                'status': 1 <= batch_size <= 200,
                'message': f'当前单次处理 {batch_size} 个客户' if batch_size else '单次处理数量未配置',
            },
            {
                'name': '分配评分阈值',
                'status': 0 <= min_score <= 100,
                'message': f'当前最低分配评分 {min_score} 分' if min_score >= 0 else '分配评分阈值未配置',
            },
        ]
        if robot_type in [None, 'allocation']:
            checks.append({
                'name': '分配员工池',
                'status': employees > 0,
                'message': f'当前可分配员工 {employees} 人' if employees else '暂无可分配员工，分配机器人不可执行',
            })
        failed_checks = [item for item in checks if not item['status']]
        return {
            'ready': not failed_checks,
            'checks': checks,
            'config': config,
            'missing_count': len(failed_checks),
            'config_summary': [
                f'单次处理 {batch_size or "未配置"} 个',
                f'分配阈值 {min_score if min_score >= 0 else "未配置"} 分',
                '自动分配已开启' if config.get('auto_allocate') else '自动分配未开启',
            ],
        }

    @classmethod
    def execute(cls, robot_type, request):
        if robot_type not in cls.ROBOTS:
            return {'code': 1, 'msg': '未知机器人类型'}
        validation = cls.validate_runtime(robot_type)
        if not validation['ready']:
            return {
                'code': 1,
                'msg': '运行前验证未通过，请先查看验证结果并完善配置',
                'validation': validation,
            }
        config = cls.get_config()
        batch_size = config['batch_size']
        if robot_type == 'classification':
            result = cls.run_classification(batch_size)
        elif robot_type == 'profile':
            result = cls.run_profile(batch_size)
        elif robot_type == 'followup':
            result = cls.run_followup(batch_size)
        elif robot_type == 'allocation':
            result = cls.run_allocation(batch_size, config['min_score_for_allocation'])

        cls.write_log(request, cls.ROBOTS[robot_type]['name'], result['msg'])
        return {
            'code': 0,
            'robot_type': robot_type,
            'robot_name': cls.ROBOTS[robot_type]['name'],
            'validation': cls.validate_runtime(robot_type),
            **result,
        }

    @classmethod
    def run_classification(cls, batch_size):
        customers = list(cls.get_public_queryset(batch_size))
        updated_count = 0
        for customer in customers:
            score, tags = cls.evaluate_customer(customer)
            customer.ai_score = score
            customer.ai_intent_tags = tags
            customer.save(update_fields=['ai_score', 'ai_intent_tags', 'update_time'])
            updated_count += 1
        return {
            'msg': f'已完成{updated_count}个公海客户分类评分',
            'processed_count': updated_count,
        }

    @classmethod
    def run_profile(cls, batch_size):
        customers = list(cls.get_public_queryset(batch_size))
        updated_count = 0
        for customer in customers:
            score, tags = cls.evaluate_customer(customer)
            customer.ai_score = max(customer.ai_score or 0, score)
            customer.ai_intent_tags = tags
            customer.ai_next_followup_suggestion = cls.build_profile_suggestion(customer, tags)
            customer.save(update_fields=[
                'ai_score', 'ai_intent_tags', 'ai_next_followup_suggestion', 'update_time'
            ])
            updated_count += 1
        return {
            'msg': f'已生成{updated_count}个公海客户画像',
            'processed_count': updated_count,
        }

    @classmethod
    def run_followup(cls, batch_size):
        customers = list(cls.get_public_queryset(batch_size))
        updated_count = 0
        for customer in customers:
            score, tags = cls.evaluate_customer(customer)
            customer.ai_score = max(customer.ai_score or 0, score)
            customer.ai_intent_tags = tags
            customer.ai_next_followup_suggestion = cls.build_followup_suggestion(customer, score, tags)
            customer.next_time = int((timezone.now() + timedelta(days=1 if score >= 70 else 3)).timestamp())
            customer.save(update_fields=[
                'ai_score', 'ai_intent_tags', 'ai_next_followup_suggestion', 'next_time', 'update_time'
            ])
            updated_count += 1
        return {
            'msg': f'已生成{updated_count}个公海客户跟进建议',
            'processed_count': updated_count,
        }

    @classmethod
    def run_allocation(cls, batch_size, min_score):
        employees = list(Admin.objects.filter(is_active=True, status=1).order_by('id'))
        if not employees:
            return {'msg': '暂无可分配员工', 'processed_count': 0}

        workloads = {
            employee.id: Customer.objects.filter(delete_time=0, belong_uid=employee.id).count()
            for employee in employees
        }
        candidates = list(Customer.objects.filter(
            delete_time=0,
            discard_time=0,
            belong_uid=0,
            ai_score__gte=min_score
        ).prefetch_related('contacts', 'follow_records').order_by('-ai_score', '-create_time', 'id')[:batch_size])
        allocated_count = 0
        now_ts = int(timezone.now().timestamp())
        with transaction.atomic():
            for customer in candidates:
                target = min(employees, key=lambda employee: (workloads.get(employee.id, 0), employee.id))
                customer.belong_uid = target.id
                customer.belong_did = getattr(target, 'did', 0) or 0
                customer.belong_time = now_ts
                customer.distribute_time = now_ts
                customer.share_ids = ''
                customer.save(update_fields=[
                    'belong_uid', 'belong_did', 'belong_time', 'distribute_time', 'share_ids', 'update_time'
                ])
                workloads[target.id] = workloads.get(target.id, 0) + 1
                allocated_count += 1
        return {
            'msg': f'已分配{allocated_count}个高意向公海客户',
            'processed_count': allocated_count,
        }

    @classmethod
    def evaluate_customer(cls, customer):
        score = 30
        tags = []
        contacts = list(customer.contacts.all())
        if contacts:
            score += 18
            tags.append('有联系人')
        if any(contact.phone for contact in contacts) or customer.tax_mobile:
            score += 15
            tags.append('可电话触达')
        if any(contact.email for contact in contacts):
            score += 8
            tags.append('可邮件触达')
        if customer.customer_source_id:
            score += 8
            tags.append('来源明确')
        if customer.grade_id:
            score += 8
            tags.append('已定级')
        if customer.industry_id:
            score += 6
            tags.append('行业明确')
        if customer.intent_status:
            score += 12
            tags.append('有意向状态')
        if customer.content or customer.market or customer.remark:
            score += 10
            tags.append('资料较完整')
        if customer.province or customer.city:
            score += 5
            tags.append('地区明确')
        if customer.follow_records.filter(delete_time=0).exists():
            score += 10
            tags.append('已有触达记录')
        if score >= 80:
            tags.insert(0, '高优先级')
        elif score >= 60:
            tags.insert(0, '中优先级')
        else:
            tags.insert(0, '待培育')
        return min(score, 100), tags[:8]

    @classmethod
    def build_profile_suggestion(cls, customer, tags):
        area = ''.join([customer.province or '', customer.city or '', customer.district or '']) or '未知地区'
        business = customer.market or customer.content or customer.remark or '暂无业务描述'
        return f'客户画像：{customer.name}，地区：{area}，特征：{"、".join(tags)}。业务线索：{business[:120]}。建议先补齐关键联系人与需求信息，再按优先级进入销售跟进。'

    @classmethod
    def build_followup_suggestion(cls, customer, score, tags):
        contact = customer.primary_contact
        contact_text = f'优先联系{contact.contact_person}' if contact else '先补充联系人信息'
        if score >= 80:
            action = '建议24小时内电话触达，确认预算、需求时间和决策人。'
        elif score >= 60:
            action = '建议3天内完成首次触达，补齐行业、规模和采购意向。'
        else:
            action = '建议先完善客户资料，再通过短信或邮件进行低频培育。'
        return f'{contact_text}；客户标签：{"、".join(tags)}；{action}'

    @classmethod
    def write_log(cls, request, robot_name, content):
        SystemLog.objects.create(
            user=request.user,
            log_type='other',
            module='客户公海AI机器人',
            action=f'{robot_name}运行',
            content=content,
            ip_address=request.META.get('REMOTE_ADDR', '0.0.0.0'),
            user_agent=request.META.get('HTTP_USER_AGENT', '')
        )


class AIRobotExecuteView(LoginRequiredMixin, View):
    """AI机器人执行API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        try:
            data = json.loads(request.body or '{}')
            robot_type = data.get('robot_type')
            result = AIRobotTaskService.execute(robot_type, request)
            return JsonResponse(result, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f'执行AI机器人失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': f'执行失败: {str(e)}'}, status=500)


class AIRobotConfigView(LoginRequiredMixin, View):
    """AI机器人配置API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        return JsonResponse({
            'code': 0,
            'msg': '获取配置成功',
            'data': AIRobotTaskService.get_config()
        }, json_dumps_params={'ensure_ascii': False})

    def post(self, request):
        try:
            data = json.loads(request.body or '{}')
            config = AIRobotTaskService.save_config(data)
            SystemLog.objects.create(
                user=request.user,
                log_type='update',
                module='客户公海AI机器人',
                action='保存机器人配置',
                content=f'配置已更新：{json.dumps(config, ensure_ascii=False)}',
                ip_address=request.META.get('REMOTE_ADDR', '0.0.0.0'),
                user_agent=request.META.get('HTTP_USER_AGENT', '')
            )
            return JsonResponse({'code': 0, 'msg': '配置保存成功', 'data': config}, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f'保存AI机器人配置失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': f'保存失败: {str(e)}'}, status=500)


class AIRobotValidateView(LoginRequiredMixin, View):
    """AI机器人运行验证API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        robot_type = request.GET.get('robot_type')
        validation = AIRobotTaskService.validate_runtime(robot_type)
        return JsonResponse({
            'code': 0,
            'msg': '验证完成',
            'data': validation,
        }, json_dumps_params={'ensure_ascii': False})


class AIRobotLogView(LoginRequiredMixin, View):
    """AI机器人日志API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        robot_type = request.GET.get('robot_type')
        queryset = SystemLog.objects.filter(module='客户公海AI机器人')
        if robot_type in AIRobotTaskService.ROBOTS:
            queryset = queryset.filter(action__contains=AIRobotTaskService.ROBOTS[robot_type]['name'])
        logs = queryset.order_by('-created_at')[:50]
        data = [{
            'action': log.action,
            'content': log.content,
            'created_at': log.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'user': log.user.name or log.user.username if log.user else ''
        } for log in logs]
        return JsonResponse({'code': 0, 'msg': '获取日志成功', 'data': data}, json_dumps_params={'ensure_ascii': False})


class MarketingRobotService:
    """营销机器人服务"""
    CONFIG_KEY = 'customer_marketing_robot_config'
    MODULE_NAME = '客户营销机器人'

    ROBOTS = {
        'customer_service': {
            'name': '智能客服机器人',
            'description': '自动回复客户咨询，沉淀客服跟进记录',
            'fields': {
                'robot_name': '智能客服小助手',
                'welcome_text': '您好！我是智能客服小助手，有什么可以帮助您的吗？',
                'work_time': '00:00-23:59',
                'batch_size': 20,
            },
        },
        'telemarketing': {
            'name': '电话营销机器人',
            'description': '筛选可电话触达客户并发起SIP外呼任务',
            'fields': {
                'call_time': '09:00-18:00',
                'script': '您好，我想了解一下您对我们产品的需求。',
                'retry_interval': 24,
                'batch_size': 20,
            },
        },
        'email_marketing': {
            'name': '邮件营销机器人',
            'description': '筛选可邮件触达客户并记录邮件营销任务',
            'fields': {
                'sender_email': '',
                'smtp_server': '',
                'subject': '客户关怀提醒',
                'template': '尊敬的客户，感谢您对我们的关注。',
                'batch_size': 20,
            },
        },
        'sms_marketing': {
            'name': '短信营销机器人',
            'description': '筛选可短信触达客户并记录短信营销任务',
            'fields': {
                'signature': '',
                'template': '尊敬的客户，您有新的优惠信息待查看。',
                'daily_limit': 1,
                'batch_size': 20,
            },
        },
        'wechat': {
            'name': '微信机器人',
            'description': '筛选客户微信触达任务并沉淀销售动作',
            'fields': {
                'robot_name': '微信销售助手',
                'welcome_text': '您好！我是您的专属销售顾问，很高兴为您服务！',
                'auto_reply': True,
                'batch_size': 20,
            },
        },
    }

    @classmethod
    def get_config(cls):
        item = SystemConfiguration.objects.filter(key=cls.CONFIG_KEY, is_active=True).first()
        saved_config = {}
        if item:
            try:
                saved_config = json.loads(item.value or '{}')
            except json.JSONDecodeError:
                saved_config = {}
        result = {}
        for robot_type, meta in cls.ROBOTS.items():
            result[robot_type] = meta['fields'].copy()
            if isinstance(saved_config.get(robot_type), dict):
                result[robot_type].update(saved_config[robot_type])
        return result

    @classmethod
    def save_config(cls, robot_type, config):
        if robot_type not in cls.ROBOTS:
            return {'code': 1, 'msg': '未知营销机器人类型'}
        current = cls.get_config()
        cleaned = cls.clean_config(robot_type, config)
        current[robot_type] = cleaned
        SystemConfiguration.objects.update_or_create(
            key=cls.CONFIG_KEY,
            defaults={
                'value': json.dumps(current, ensure_ascii=False),
                'description': '客户营销机器人运行配置',
                'is_active': True,
            }
        )
        return {'code': 0, 'msg': '配置保存成功', 'data': cleaned}

    @classmethod
    def clean_config(cls, robot_type, config):
        defaults = cls.ROBOTS[robot_type]['fields'].copy()
        cleaned = defaults.copy()
        for key in defaults:
            if key in config:
                cleaned[key] = config[key]
        if 'batch_size' in cleaned:
            cleaned['batch_size'] = max(1, min(int(cleaned.get('batch_size') or defaults['batch_size']), 100))
        if robot_type == 'sms_marketing':
            cleaned['daily_limit'] = max(1, min(int(cleaned.get('daily_limit') or 1), 20))
        if robot_type == 'telemarketing':
            cleaned['retry_interval'] = max(1, min(int(cleaned.get('retry_interval') or 24), 168))
        if robot_type == 'wechat':
            cleaned['auto_reply'] = str(cleaned.get('auto_reply', '')).lower() in ['1', 'true', 'on', 'yes']
        return cleaned

    @classmethod
    def get_robot_data(cls):
        configs = cls.get_config()
        today_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        robots = []
        for robot_type, meta in cls.ROBOTS.items():
            stats = cls.get_robot_stats(robot_type, today_start)
            validation = cls.validate_robot(robot_type, configs.get(robot_type, {}))
            robots.append({
                'type': robot_type,
                'name': meta['name'],
                'description': meta['description'],
                'status': 1 if validation['ready'] else 0,
                'validation': validation,
                'missing_count': validation['missing_count'],
                'config_summary': validation['config_summary'],
                **stats,
            })
        return {'robots': robots, 'config': configs}

    @classmethod
    def get_robot_status(cls, robot_type, config):
        validation = cls.validate_robot(robot_type, config)
        return 1 if validation['ready'] else 0

    @classmethod
    def validate_robot(cls, robot_type, config=None):
        if robot_type not in cls.ROBOTS:
            return {
                'ready': False,
                'checks': [{
                    'name': '机器人类型',
                    'status': False,
                    'message': '未知营销机器人类型',
                }],
                'config': {},
                'missing_count': 1,
                'config_summary': [],
            }
        config = config or cls.get_config().get(robot_type, cls.ROBOTS[robot_type]['fields'])
        try:
            batch_size = int(config.get('batch_size') or 0)
        except (TypeError, ValueError):
            batch_size = 0
        checks = [
            {
                'name': '单次处理数量',
                'status': 1 <= batch_size <= 100,
                'message': f'当前单次处理 {batch_size} 个客户' if batch_size else '单次处理数量未配置',
            }
        ]
        if robot_type == 'customer_service':
            checks.append({
                'name': '欢迎语配置',
                'status': bool(config.get('welcome_text')),
                'message': '已配置客服欢迎语' if config.get('welcome_text') else '请配置客服欢迎语',
            })
        elif robot_type == 'telemarketing':
            phone_customers = Customer.objects.filter(delete_time=0).filter(Q(contacts__phone__gt='') | Q(tax_mobile__gt='')).distinct().count()
            checks.extend([
                {
                    'name': '外呼客户数据',
                    'status': phone_customers > 0,
                    'message': f'当前可外呼客户 {phone_customers} 个' if phone_customers else '暂无可外呼客户',
                },
                {
                    'name': '话术模板',
                    'status': bool(config.get('script')),
                    'message': '已配置电话话术' if config.get('script') else '请配置电话话术',
                },
            ])
        elif robot_type == 'email_marketing':
            email_customers = Customer.objects.filter(delete_time=0, contacts__email__gt='').distinct().count()
            checks.extend([
                {
                    'name': '邮件客户数据',
                    'status': email_customers > 0,
                    'message': f'当前可邮件触达客户 {email_customers} 个' if email_customers else '暂无邮箱客户',
                },
                {
                    'name': '邮件主题',
                    'status': bool(config.get('subject')),
                    'message': '已配置邮件主题' if config.get('subject') else '请配置邮件主题',
                },
                {
                    'name': '邮件模板',
                    'status': bool(config.get('template')),
                    'message': '已配置邮件模板' if config.get('template') else '请配置邮件模板',
                },
            ])
        elif robot_type == 'sms_marketing':
            phone_customers = Customer.objects.filter(delete_time=0).filter(Q(contacts__phone__gt='') | Q(tax_mobile__gt='')).distinct().count()
            checks.extend([
                {
                    'name': '短信客户数据',
                    'status': phone_customers > 0,
                    'message': f'当前可短信触达客户 {phone_customers} 个' if phone_customers else '暂无手机号客户',
                },
                {
                    'name': '短信模板',
                    'status': bool(config.get('template')),
                    'message': '已配置短信模板' if config.get('template') else '请配置短信模板',
                },
            ])
        elif robot_type == 'wechat':
            phone_customers = Customer.objects.filter(delete_time=0).filter(Q(contacts__phone__gt='') | Q(tax_mobile__gt='')).distinct().count()
            checks.extend([
                {
                    'name': '微信触达客户',
                    'status': phone_customers > 0,
                    'message': f'当前可触达客户 {phone_customers} 个' if phone_customers else '暂无可触达客户',
                },
                {
                    'name': '欢迎语配置',
                    'status': bool(config.get('welcome_text')),
                    'message': '已配置微信欢迎语' if config.get('welcome_text') else '请配置微信欢迎语',
                },
            ])
        failed_checks = [item for item in checks if not item['status']]
        summary_map = {
            'customer_service': [
                f'机器人名称：{config.get("robot_name") or "未配置"}',
                f'工作时间：{config.get("work_time") or "未配置"}',
                f'单次处理：{batch_size or "未配置"} 个',
            ],
            'telemarketing': [
                f'拨打时间：{config.get("call_time") or "未配置"}',
                f'重拨间隔：{config.get("retry_interval") or "未配置"} 小时',
                f'单次处理：{batch_size or "未配置"} 个',
            ],
            'email_marketing': [
                f'发送邮箱：{config.get("sender_email") or "未配置"}',
                f'SMTP服务器：{config.get("smtp_server") or "未配置"}',
                f'单次处理：{batch_size or "未配置"} 个',
            ],
            'sms_marketing': [
                f'短信签名：{config.get("signature") or "未配置"}',
                f'每日次数：{config.get("daily_limit") or "未配置"}',
                f'单次处理：{batch_size or "未配置"} 个',
            ],
            'wechat': [
                f'机器人名称：{config.get("robot_name") or "未配置"}',
                '自动回复已开启' if config.get('auto_reply') else '自动回复未开启',
                f'单次处理：{batch_size or "未配置"} 个',
            ],
        }
        return {
            'ready': not failed_checks,
            'checks': checks,
            'config': config,
            'missing_count': len(failed_checks),
            'config_summary': summary_map.get(robot_type, []),
        }

    @classmethod
    def get_robot_stats(cls, robot_type, today_start):
        log_count = SystemLog.objects.filter(module=cls.MODULE_NAME, action__contains=cls.ROBOTS[robot_type]['name']).count()
        today_log_count = SystemLog.objects.filter(
            module=cls.MODULE_NAME,
            action__contains=cls.ROBOTS[robot_type]['name'],
            created_at__gte=today_start
        ).count()
        last_log = SystemLog.objects.filter(
            module=cls.MODULE_NAME,
            action__contains=cls.ROBOTS[robot_type]['name']
        ).order_by('-created_at').first()
        if robot_type == 'telemarketing':
            today_calls = CallRecord.objects.filter(call_time__gte=today_start).count()
            connected_calls = CallRecord.objects.filter(call_time__gte=today_start, status=1).count()
            avg_duration = CallRecord.objects.filter(call_time__gte=today_start, status=1).aggregate(avg=models.Avg('duration'))['avg'] or 0
            return {
                'metric_one': today_calls,
                'metric_one_label': '今日通话',
                'metric_two': f'{AIRobotTaskService._ratio(connected_calls, today_calls) * 100:.0f}%',
                'metric_two_label': '接通率',
                'metric_three': f'{int(avg_duration // 60)}min',
                'metric_three_label': '平均时长',
                'last_run_time': last_log.created_at.strftime('%Y-%m-%d %H:%M:%S') if last_log else '暂无运行',
            }
        labels = {
            'customer_service': ('活跃客户', '今日回复', '解决率'),
            'email_marketing': ('今日发送', '任务批次', '完成率'),
            'sms_marketing': ('今日发送', '任务批次', '完成率'),
            'wechat': ('今日添加', '任务批次', '今日对话'),
        }[robot_type]
        return {
            'metric_one': today_log_count,
            'metric_one_label': labels[0],
            'metric_two': log_count,
            'metric_two_label': labels[1],
            'metric_three': '100%' if log_count else '0%',
            'metric_three_label': labels[2],
            'last_run_time': last_log.created_at.strftime('%Y-%m-%d %H:%M:%S') if last_log else '暂无运行',
        }

    @classmethod
    def execute(cls, robot_type, request):
        if robot_type not in cls.ROBOTS:
            return {'code': 1, 'msg': '未知营销机器人类型'}
        if robot_type in {'email_marketing', 'sms_marketing', 'wechat'}:
            return {'code': 1, 'msg': '该营销活动执行器已停用，请通过营销活动管理执行'}
        if request is None or not getattr(request, 'user', None):
            return {'code': 1, 'msg': '执行营销任务需要有效的用户请求'}
        config = cls.get_config().get(robot_type, cls.ROBOTS[robot_type]['fields'])
        validation = cls.validate_robot(robot_type, config)
        if not validation['ready']:
            return {
                'code': 1,
                'msg': '运行前验证未通过，请先查看验证结果并完善配置',
                'validation': validation,
            }
        handlers = {
            'customer_service': cls.run_customer_service,
            'telemarketing': cls.run_telemarketing,
        }
        result = handlers[robot_type](request, config)
        cls.write_log(request, cls.ROBOTS[robot_type]['name'], result['msg'])
        return {
            'code': 0,
            'robot_type': robot_type,
            'robot_name': cls.ROBOTS[robot_type]['name'],
            'validation': cls.validate_robot(robot_type, config),
            **result,
        }

    @classmethod
    def get_target_customers(cls, batch_size, contact_type=None):
        queryset = Customer.objects.filter(delete_time=0).prefetch_related('contacts').order_by('-ai_score', '-create_time', 'id')
        if contact_type == 'phone':
            queryset = queryset.filter(Q(contacts__phone__gt='') | Q(tax_mobile__gt='')).distinct()
        elif contact_type == 'email':
            queryset = queryset.filter(contacts__email__gt='').distinct()
        return list(queryset[:batch_size])

    @classmethod
    def run_customer_service(cls, request, config):
        customers = cls.get_target_customers(int(config.get('batch_size') or 20))
        for customer in customers:
            FollowRecord.objects.create(
                customer=customer,
                follow_type='other',
                content=f'{config.get("robot_name", "智能客服机器人")}已生成客服接待话术：{config.get("welcome_text", "")}',
                follow_user=request.user,
            )
        return {'msg': f'已为{len(customers)}个客户生成客服接待任务', 'processed_count': len(customers)}

    @classmethod
    def run_telemarketing(cls, request, config):
        customers = cls.get_target_customers(int(config.get('batch_size') or 20), 'phone')
        created_count = 0
        for customer in customers:
            contact = customer.primary_contact
            phone = contact.phone if contact and contact.phone else customer.tax_mobile
            if not phone:
                continue
            CallRecord.objects.create(
                create_user=request.user,
                customer=customer,
                customer_name=customer.name,
                phone=phone,
                status=0,
                remark=f'电话营销机器人待外呼；话术：{config.get("script", "")}',
            )
            created_count += 1
        return {'msg': f'已创建{created_count}个电话营销外呼任务', 'processed_count': created_count}

    @classmethod
    def write_log(cls, request, robot_name, content):
        SystemLog.objects.create(
            user=request.user,
            log_type='other',
            module=cls.MODULE_NAME,
            action=f'{robot_name}运行',
            content=content,
            ip_address=request.META.get('REMOTE_ADDR', '0.0.0.0'),
            user_agent=request.META.get('HTTP_USER_AGENT', '')
        )


class MarketingRobotDataView(LoginRequiredMixin, View):
    """营销机器人数据API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        data = MarketingRobotService.get_robot_data()
        return JsonResponse({
            'code': 0,
            'msg': '获取数据成功',
            'data': data['robots'],
            'count': len(data['robots']),
            'config': data['config'],
        }, json_dumps_params={'ensure_ascii': False})


class MarketingRobotConfigView(LoginRequiredMixin, View):
    """营销机器人配置API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        try:
            data = json.loads(request.body or '{}')
            robot_type = data.get('robot_type')
            config = data.get('config') or {}
            result = MarketingRobotService.save_config(robot_type, config)
            if result.get('code') == 0:
                SystemLog.objects.create(
                    user=request.user,
                    log_type='update',
                    module=MarketingRobotService.MODULE_NAME,
                    action=f'{MarketingRobotService.ROBOTS[robot_type]["name"]}配置',
                    content=f'配置已更新：{json.dumps(result["data"], ensure_ascii=False)}',
                    ip_address=request.META.get('REMOTE_ADDR', '0.0.0.0'),
                    user_agent=request.META.get('HTTP_USER_AGENT', '')
                )
            return JsonResponse(result, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f'保存营销机器人配置失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': f'保存失败: {str(e)}'}, status=500)


class MarketingRobotExecuteView(LoginRequiredMixin, View):
    """营销机器人执行API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        try:
            data = json.loads(request.body or '{}')
            result = MarketingRobotService.execute(data.get('robot_type'), request)
            return JsonResponse(result, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f'执行营销机器人失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': f'执行失败: {str(e)}'}, status=500)


class MarketingRobotValidateView(LoginRequiredMixin, View):
    """营销机器人运行验证API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        robot_type = request.GET.get('robot_type')
        validation = MarketingRobotService.validate_robot(robot_type)
        return JsonResponse({
            'code': 0,
            'msg': '验证完成',
            'data': validation,
        }, json_dumps_params={'ensure_ascii': False})


class MarketingRobotLogView(LoginRequiredMixin, View):
    """营销机器人日志API"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        robot_type = request.GET.get('robot_type')
        queryset = SystemLog.objects.filter(module=MarketingRobotService.MODULE_NAME)
        if robot_type in MarketingRobotService.ROBOTS:
            queryset = queryset.filter(action__contains=MarketingRobotService.ROBOTS[robot_type]['name'])
        logs = queryset.order_by('-created_at')[:50]
        data = [{
            'action': log.action,
            'content': log.content,
            'created_at': log.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'user': log.user.name or log.user.username if log.user else ''
        } for log in logs]
        return JsonResponse({'code': 0, 'msg': '获取日志成功', 'data': data}, json_dumps_params={'ensure_ascii': False})

# 爬虫任务批量删除
class SpiderTaskBatchDeleteView(LoginRequiredMixin, View):
    """爬虫任务批量删除"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def post(self, request):
        try:
            import json
            data = json.loads(request.body)
            ids = data.get('ids', [])
            
            if not ids:
                return JsonResponse({'status': 'error', 'message': '请选择要删除的任务'}, status=400)
            
            tasks = SpiderTask.objects.filter(id__in=ids, delete_time=0)
            if not request.user.has_perm('spider.change_acquisitiontask'):
                tasks = tasks.filter(create_user=request.user)
            if tasks.count() != len(set(ids)):
                return JsonResponse({'status': 'error', 'message': '任务不存在或不在可操作范围内'}, status=404)
            tasks.delete()
            
            return JsonResponse({'status': 'success', 'message': f'成功删除{len(ids)}个任务'})
        except Exception as e:
            logger.error(f'批量删除爬虫任务失败: {str(e)}')
            return JsonResponse({'status': 'error', 'message': f'删除失败: {str(e)}'}, status=500)

# 爬虫任务启动和停止
class SpiderTaskStartView(LoginRequiredMixin, View):
    """启动爬虫任务"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def post(self, request, pk):
        try:
            task = SpiderTask.objects.get(id=pk)
            task.start()
            
            return JsonResponse({'status': 'success', 'message': '任务启动成功'})
        except Exception as e:
            logger.error(f'启动爬虫任务失败: {str(e)}')
            return JsonResponse({'status': 'error', 'message': f'启动失败: {str(e)}'}, status=500)

class SpiderTaskStopView(LoginRequiredMixin, View):
    """停止爬虫任务"""
    login_url = '/user/login/'
    redirect_field_name = 'next'
    
    def post(self, request, pk):
        try:
            # 这里可以添加实际的停止逻辑
            # task = SpiderTask.objects.get(id=pk)
            # task.stop()
            
            return JsonResponse({'status': 'success', 'message': '任务停止成功'})
        except Exception as e:
            logger.error(f'停止爬虫任务失败: {str(e)}')
            return JsonResponse({'status': 'error', 'message': f'停止失败: {str(e)}'}, status=500)




# 客户字段管理视图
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
@require_POST
def sip_call(request):
    """SIP拨号接口"""
    import time
    from django.http import JsonResponse
    from .models import CallRecord
    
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
    from .models import CallRecord
    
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

@login_required
def follow_field_list_data(request):
    """跟进字段列表数据API"""
    from .models import FollowField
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
        from .models import FollowField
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
        from .models import FollowField
        field = FollowField.objects.get(id=pk)
        field.delete()
        
        return JsonResponse({'code': 0, 'msg': '删除成功'})
        
    except FollowField.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '字段不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})

# 订单字段管理视图
@login_required
def order_field_list_data(request):
    """订单字段列表数据API"""
    from .models import OrderField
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
        fields = OrderField.objects.filter(query).order_by('sort_order', 'id')
        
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
                'is_summary': field.is_summary,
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
def order_field_toggle(request, pk):
    """切换订单字段状态"""
    try:
        from .models import OrderField
        field = OrderField.objects.get(id=pk)
        field.is_active = not field.is_active
        field.save()
        
        status_text = '启用' if field.is_active else '禁用'
        return JsonResponse({'code': 0, 'msg': f'字段已{status_text}'})
        
    except OrderField.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '字段不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})

@login_required
def order_field_delete(request, pk):
    """删除订单字段"""
    try:
        from .models import OrderField
        field = OrderField.objects.get(id=pk)
        field.delete()
        
        return JsonResponse({'code': 0, 'msg': '删除成功'})
        
    except OrderField.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '字段不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})

@login_required
def follow_field_sync(request):
    """同步跟进字段配置"""
    from django.http import JsonResponse
    from .models import FollowField, FollowRecord, FollowRecordCustomFieldValue
    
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
def order_field_sync(request):
    """同步订单字段配置"""
    from django.http import JsonResponse
    from .models import OrderField, CustomerOrder, CustomerOrderCustomFieldValue
    
    if request.method == 'POST':
        try:
            # 获取所有启用的订单字段
            active_fields = OrderField.objects.filter(is_active=True)
            
            # 获取所有订单记录
            orders = CustomerOrder.objects.all()
            
            # 为每个订单同步字段
            sync_count = 0
            for order in orders:
                for field in active_fields:
                    # 检查是否已存在对应的自定义字段值记录
                    custom_field_value, created = CustomerOrderCustomFieldValue.objects.get_or_create(
                        order=order,
                        field=field,
                        defaults={'value': ''}
                    )
                    if created:
                        sync_count += 1

            # 返回成功响应
            return JsonResponse({
                'status': 'success',
                'message': f'成功同步 {sync_count} 个订单字段配置'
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


class CustomerSelectView(LoginRequiredMixin, View):
    """客户选择视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        """渲染客户选择页面"""
        return render(request, 'customer/customer_select.html')

    def post(self, request):
        """获取客户列表数据"""
        try:
            # 获取查询参数
            search = request.POST.get('search', '')
            page, limit = get_pagination_params(
                request,
                default_limit=10,
                params=request.POST,
            )
            
            # 构建查询条件
            queryset = Customer.objects.filter(delete_time=0).prefetch_related(
                Prefetch(
                    'contacts',
                    queryset=Contact.objects.order_by('-is_primary', 'id'),
                    to_attr='select_list_contacts',
                )
            )
            
            if search:
                queryset = queryset.filter(
                    Q(name__icontains=search) | 
                    Q(contacts__contact_person__icontains=search) |
                    Q(contacts__phone__icontains=search)
                ).distinct()
            
            # 分页处理
            total_count = queryset.count()
            start = (page - 1) * limit
            end = start + limit
            customers = list(queryset[start:end])
            
            # 构建返回数据
            data = []
            for customer in customers:
                # 获取主要联系人信息
                contacts = getattr(customer, 'select_list_contacts', [])
                primary_contact = contacts[0] if contacts else None
                
                contact_name = primary_contact.contact_person if primary_contact else ''
                phone = primary_contact.phone if primary_contact else ''
                
                data.append({
                    'id': customer.id,
                    'name': customer.name,
                    'contact_name': contact_name,
                    'phone': phone,
                    'address': customer.address,
                    'create_time': customer.create_time.strftime('%Y-%m-%d') if customer.create_time else ''
                })
            
            return JsonResponse({
                'code': 0,
                'msg': '',
                'count': total_count,
                'data': data
            })
            
        except Exception as e:
            logger.error(f"获取客户列表失败: {str(e)}")
            return JsonResponse({
                'code': 1,
                'msg': f'获取客户列表失败: {str(e)}'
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


@login_required
def order_field_list(request):
    if not _is_embedded_field_management_request(request):
        return redirect(_field_management_url('order-field'))
    return generic_list_view(
        request,
        OrderField,
        'customer/order_field_list.html',
        search_fields=['name', 'field_name'],
        list_url=reverse_lazy('customer:order_field_list_data'),
        add_url=reverse_lazy('customer:order_field_form'),
        edit_url='/customer/order/field/form/{id}/',
        delete_url='/customer/order/field/delete/{id}/',
    )


@login_required
def order_field_form(request, pk=None):
    return generic_form_view(
        request,
        OrderField,
        OrderFieldForm,
        'customer/order_field_form.html',
        'customer:order_field_list',
        pk
    )


