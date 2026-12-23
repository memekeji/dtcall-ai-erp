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

