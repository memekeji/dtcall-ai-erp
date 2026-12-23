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

from .contacts import _contact_from_candidate
from .custom_fields import CUSTOMER_INDUSTRY_KEYWORDS, MUNICIPALITIES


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


