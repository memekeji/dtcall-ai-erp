from .forms import (
    ContractCategoryForm, ProductCategoryForm, ServiceCategoryForm,
    ServiceForm, SupplierForm, PurchaseCategoryForm, PurchaseItemForm, ProductForm,
    SupplierFrameworkContractForm, SupplierFrameworkRevisionForm
)
from .models import (
    ContractCategory, ProductCategory, ServiceCategory,
    Product, Service, Supplier, PurchaseCategory, PurchaseItem,
    ContractCate, SupplierFrameworkContract, SupplierFrameworkContractRevision, framework_expiry_cutoff
)
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.http import Http404, FileResponse
from django.views import View
from rest_framework import serializers, viewsets
from django.core.paginator import Paginator
from .models import Contract, Purchase
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from datetime import timedelta
from django.db.models import Q
from urllib.parse import quote
import json
import logging
import time
import difflib
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.core.files.base import ContentFile
from django.contrib import messages

from apps.common.utils import (
    timestamp_to_date, safe_int, parse_date_range
)
from apps.common.constants import ApiResponseCode, CommonConstant
from apps.common.business_context import BusinessContextError, get_business_context
from apps.user.models import Admin
from apps.user.api_permissions import RoleActionPermission
from .ai_views import reviewable_contracts

logger = logging.getLogger(__name__)


def _format_datetime_value(value, format_str='%Y-%m-%d %H:%M'):
    if not value:
        return ''
    if isinstance(value, (int, float)):
        return timestamp_to_date(value, format_str)
    if hasattr(value, 'strftime'):
        return value.strftime(format_str)
    return str(value)


def _to_decimal(value):
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0')


def _filter_active(queryset):
    model = queryset.model
    if model == Contract:
        return queryset.filter(delete_time=CommonConstant.DELETE_TIME_ZERO)
    if model == ContractCate:
        return queryset.filter(delete_time=CommonConstant.DELETE_TIME_ZERO, status=1)
    if hasattr(model, 'delete_time'):
        return queryset.filter(delete_time__isnull=True)
    if hasattr(model, 'is_active'):
        return queryset.filter(is_active=True)
    return queryset


def _get_active_object(model, object_id):
    return get_object_or_404(_filter_active(model.objects.all()), id=object_id)


def _build_choice_queryset(model, current_id=None):
    queryset = _filter_active(model.objects.all())
    if current_id:
        queryset = queryset | model.objects.filter(id=current_id)
    return queryset.distinct()


def _serialize_basic_data_response(queryset, request, formatter, order_by='-created_at', search_fields=None):
    params = request.GET.dict()
    search = params.get('search') or params.get('keywords')
    if search:
        search_fields = search_fields or ['name', 'code']
        conditions = Q()
        for field in search_fields:
            conditions |= Q(**{f'{field}__icontains': search})
        queryset = queryset.filter(conditions)

    page = safe_int(params.get('page'), 1)
    limit = safe_int(params.get('limit'), CommonConstant.DEFAULT_PAGE_SIZE)
    paginator = Paginator(queryset.order_by(order_by), limit)
    page_obj = paginator.get_page(page)

    return JsonResponse({
        'code': 0,
        'msg': '',
        'count': paginator.count,
        'data': [formatter(item) for item in page_obj]
    })


def _soft_delete_object(model, object_id):
    obj = _get_active_object(model, object_id)
    if hasattr(model, 'delete_time'):
        value = int(time.time()) if model in [Contract, ContractCate] else timezone.now()
        setattr(obj, 'delete_time', value)
        obj.save(update_fields=['delete_time'])
    elif hasattr(model, 'is_active'):
        obj.is_active = False
        obj.save(update_fields=['is_active'])
    else:
        obj.delete()
    return obj


def _json_success(message='操作成功'):
    return JsonResponse({'success': True, 'code': 0, 'message': message, 'msg': message})


def _json_error(message):
    return JsonResponse({'success': False, 'code': 1, 'message': message, 'msg': message})


def _get_contract_scan_file(request):
    scan_file = request.FILES.get('scan_file') or request.FILES.get('contract_scan')
    if not scan_file:
        return None

    filename = scan_file.name.lower()
    allowed_extensions = ('.pdf', '.jpg', '.jpeg', '.png', '.tif', '.tiff')
    if not filename.endswith(allowed_extensions):
        raise ValueError('请上传PDF或图片格式的合同扫描件')
    return scan_file


def _get_basic_data_model(model_name):
    model_map = {
        'contract_category': ContractCategory,
        'product_category': ProductCategory,
        'product': Product,
        'service_category': ServiceCategory,
        'service': Service,
        'supplier': Supplier,
        'purchase_category': PurchaseCategory,
        'purchase_item': PurchaseItem,
    }
    return model_map.get(model_name)


def _build_list_context(
        page_title,
        add_button_label,
        list_url_name='',
        add_url_name='',
        edit_url_name='',
        delete_model_name=''):
    edit_url = ''
    if edit_url_name:
        edit_url = reverse(edit_url_name, kwargs={'id': 0}).replace('/0/', '/{id}/')

    delete_url = ''
    if delete_model_name:
        delete_url = reverse(
            'contract:basic_data_delete',
            kwargs={'model_name': delete_model_name, 'id': 0}
        ).replace('/0/', '/{id}/')

    return {
        'page_title': page_title,
        'add_button_label': add_button_label,
        'list_url': reverse(list_url_name) if list_url_name else '',
        'add_url': reverse(add_url_name) if add_url_name else '',
        'edit_url': edit_url,
        'delete_url': delete_url,
    }


class ContractBasicDataDeleteView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def post(self, request, model_name, id):
        model = _get_basic_data_model(model_name)
        if not model:
            return _json_error('无效的数据类型')
        resource = {'product_category': 'product', 'service_category': 'service'}.get(model_name, model_name)
        if not request.user.has_perm(f'user.delete_{resource}'):
            return JsonResponse({'code': 403, 'msg': '您没有权限删除此基础数据'}, status=403)
        try:
            _soft_delete_object(model, id)
            return _json_success('删除成功')
        except Exception as e:
            logger.error(f'删除合同基础数据失败: {str(e)}', exc_info=True)
            return _json_error('删除失败，请确认数据状态后重试')


class BasicDataListView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'
    model = None
    template_name = ''
    page_title = ''
    list_url_name = ''
    add_url_name = ''
    edit_url_name = ''
    delete_model_name = ''
    add_button_label = '新增'
    formatter = None
    order_by = '-created_at'
    search_fields = None
    select_related = None

    def get_queryset(self):
        queryset = _filter_active(self.model.objects.all())
        if self.select_related:
            queryset = queryset.select_related(*self.select_related)
        return queryset

    def get(self, request):
        if _is_data_request(request):
            return self.get_data_list(request)
        return render(request, self.template_name, self.get_context_data())

    def get_context_data(self):
        return _build_list_context(
            self.page_title,
            self.add_button_label,
            self.list_url_name,
            self.add_url_name,
            self.edit_url_name,
            self.delete_model_name
        )

    def get_data_list(self, request):
        return _serialize_basic_data_response(
            self.get_queryset(),
            request,
            self.formatter,
            order_by=self.order_by,
            search_fields=self.search_fields
        )


class BasicDataCreateView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    form_class = None
    template_name = ''
    log_label = '基础数据'
    page_title = '基础数据'
    save_error_message = '保存失败，请检查信息后重试'

    def get(self, request):
        form = self.form_class()
        return render(
            request,
            self.template_name,
            {'form': form, 'object': None, 'page_title': self.page_title},
        )

    def post(self, request):
        form = self.form_class(request.POST, request.FILES)
        return self._save_form(form, request)

    def _save_form(self, form, request=None):
        if not form.is_valid():
            details = []
            for field_name, errors in form.errors.items():
                field = form.fields.get(field_name)
                label = field.label if field else '表单'
                details.extend(f'{label}：{error}' for error in errors)
            return JsonResponse(
                {
                    'code': 1,
                    'msg': '；'.join(details) or '表单验证失败',
                    'errors': form.errors,
                }
            )
        try:
            form.save()
            return JsonResponse({'code': 0, 'msg': '保存成功'})
        except Exception as e:
            logger.error(f'保存{self.log_label}失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': self.save_error_message})


class BasicDataUpdateView(BasicDataCreateView):
    model = None

    def get_object(self, object_id):
        return _get_active_object(self.model, object_id)

    def get(self, request, id):
        obj = self.get_object(id)
        form = self.form_class(instance=obj)
        return render(
            request,
            self.template_name,
            {'form': form, 'object': obj, 'page_title': self.page_title},
        )

    def post(self, request, id):
        obj = self.get_object(id)
        form = self.form_class(request.POST, request.FILES, instance=obj)
        return self._save_form(form, request)


def _parse_json_request(request):
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


def _get_request_params(request):
    if request.method == 'POST':
        return request.POST
    return request.GET


def _is_data_request(request):
    return (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or request.path.rstrip('/').endswith('datalist')
        or request.path.rstrip('/').endswith('archivelist')
        or request.path.rstrip('/').endswith('stoplist')
        or request.path.rstrip('/').endswith('voidlist')
    )


def _base_active_contract_queryset():
    return Contract.objects.filter(
        delete_time=CommonConstant.DELETE_TIME_ZERO,
        archive_time=CommonConstant.DELETE_TIME_ZERO,
        stop_time=CommonConstant.DELETE_TIME_ZERO,
        void_time=CommonConstant.DELETE_TIME_ZERO
    )


def _parse_int_ids(value):
    if value is None:
        return []
    if not isinstance(value, (list, tuple, set)):
        value = [value]
    ids = []
    for item in value:
        item_id = safe_int(item, 0)
        if item_id > 0 and item_id not in ids:
            ids.append(item_id)
    return ids


def _normalize_date_text(value):
    value = (value or '').strip()
    if not value:
        return None
    for format_str in ['%Y-%m-%d', '%Y-%m-%d %H:%M:%S']:
        try:
            return datetime.strptime(value, format_str).date()
        except ValueError:
            continue
    return None


def _normalize_decimal_text(value):
    decimal_value = _to_decimal(value)
    if decimal_value < 0:
        return None
    return decimal_value


def _normalize_user_id(value):
    user_id = safe_int(value, 0)
    return user_id if user_id > 0 else None


def _get_active_contract_categories():
    return ContractCate.objects.filter(
        status=1,
        delete_time=CommonConstant.DELETE_TIME_ZERO
    ).order_by('id')


def _get_purchase_form_context(purchase=None):
    from apps.project.models import Project

    selected_project_id = purchase.project_id if purchase else 0
    return {
        'purchase': purchase,
        'contract_categories': _get_active_contract_categories(),
        'admin_users': Admin.objects.filter(status=1).order_by('id'),
        'projects': Project.objects.filter(delete_time__isnull=True).order_by('-create_time')[:200],
        'selected_project_id': selected_project_id,
    }


def _parse_contract_operation_request(request, action=None):
    data = _parse_json_request(request)
    if action:
        data['action'] = action
    contract_id = safe_int(data.get('id'), 0)
    if contract_id <= 0:
        raise ValueError('缺少合同ID')
    try:
        contract = get_object_or_404(
            Contract,
            id=contract_id,
            delete_time=CommonConstant.DELETE_TIME_ZERO
        )
    except Http404:
        raise ValueError('未找到可操作的合同记录')
    return data, contract


def _build_purchase_payload(params, request_user=None, require_all=True):
    field_names = [
        'name', 'code', 'cate_id', 'types', 'amount', 'sign_time',
        'payment_due_date', 'start_time', 'end_time', 'check_status', 'remark', 'share_ids',
        'check_uids', 'check_history_uids', 'file_ids', 'project_id'
    ]
    payload = {}

    for field in field_names:
        if field in params:
            payload[field] = params.get(field)

    for field in ['cate_id', 'types', 'check_status', 'project_id']:
        if field in payload:
            payload[field] = safe_int(payload.get(field), 0)
            if field == 'project_id' and payload[field] <= 0:
                payload[field] = None

    for field in ['amount']:
        if field in payload:
            amount = _normalize_decimal_text(payload.get(field))
            if amount is None:
                raise ValueError('采购金额不能小于0')
            payload[field] = amount

    for field in ['sign_time', 'payment_due_date', 'start_time', 'end_time']:
        if field in payload:
            date_value = _normalize_date_text(payload.get(field))
            if require_all and not date_value:
                raise ValueError('请选择有效的日期')
            if date_value:
                payload[field] = date_value
            else:
                payload.pop(field, None)

    if payload.get('payment_due_date') and payload.get('sign_time'):
        if payload['payment_due_date'] < payload['sign_time']:
            raise ValueError('付款到期日不能早于签订日期')

    for field in ['prepared_uid', 'sign_uid', 'keeper_uid']:
        if field in params:
            payload[f'{field}_id'] = _normalize_user_id(params.get(field))

    if require_all:
        required_fields = ['code', 'name', 'cate_id', 'amount', 'sign_time', 'start_time', 'end_time']
        if any(not payload.get(field) for field in required_fields):
            raise ValueError('请完整填写采购合同必填信息')
        if payload['end_time'] <= payload['start_time']:
            raise ValueError('结束时间必须大于开始时间')
    elif 'start_time' in payload and 'end_time' in payload and payload['end_time'] <= payload['start_time']:
        raise ValueError('结束时间必须大于开始时间')

    if request_user and getattr(request_user, 'is_authenticated', False):
        payload['admin_id'] = request_user.id
        for field in ['prepared_uid_id', 'sign_uid_id', 'keeper_uid_id']:
            if field not in payload or payload[field] is None:
                payload[field] = request_user.id
    elif not require_all:
        for field in ['prepared_uid_id', 'sign_uid_id', 'keeper_uid_id']:
            if field in payload and payload[field] is None:
                payload.pop(field, None)

    return payload


def _build_contract_payload(params, request_user=None, require_all=True):
    if 'cate_id' not in params and 'category_id' in params:
        params = params.copy()
        params['cate_id'] = params.get('category_id')

    field_names = [
        'pid', 'code', 'name', 'cate_id', 'types', 'subject_id',
        'customer_id', 'customer', 'contact_name', 'contact_mobile',
        'contact_address', 'start_time', 'end_time', 'prepared_uid',
        'sign_uid', 'keeper_uid', 'share_ids', 'file_ids', 'sign_time',
        'did', 'cost', 'content', 'is_tax', 'tax', 'remark',
        'check_status', 'check_flow_id', 'check_step_sort', 'check_uids',
        'check_last_uid', 'check_history_uids', 'check_copy_uids'
    ]
    payload = {}

    for field in field_names:
        if field in params:
            payload[field] = params.get(field)

    int_fields = [
        'pid', 'cate_id', 'types', 'customer_id', 'prepared_uid',
        'sign_uid', 'keeper_uid', 'did', 'is_tax', 'check_status',
        'check_flow_id', 'check_step_sort'
    ]
    for field in int_fields:
        if field in payload:
            payload[field] = safe_int(payload.get(field), 0)

    for field in ['cost', 'tax']:
        if field in payload:
            decimal_value = _normalize_decimal_text(payload.get(field))
            if decimal_value is None:
                raise ValueError('金额不能小于0')
            payload[field] = decimal_value

    for field in ['sign_time', 'start_time', 'end_time']:
        if field in payload:
            date_value = _normalize_date_text(payload.get(field))
            if date_value:
                payload[field] = int(time.mktime(date_value.timetuple()))
            elif require_all:
                raise ValueError('请选择有效的日期')
            else:
                payload.pop(field, None)

    if payload.get('is_tax') != 1:
        payload['tax'] = Decimal('0')

    if require_all:
        required_fields = ['code', 'name', 'customer', 'cost', 'sign_time', 'start_time', 'end_time']
        if any(payload.get(field) in [None, ''] for field in required_fields):
            raise ValueError('请完整填写合同必填信息')
        if payload['end_time'] <= payload['start_time']:
            raise ValueError('结束时间必须大于开始时间')
    elif 'start_time' in payload and 'end_time' in payload and payload['end_time'] <= payload['start_time']:
        raise ValueError('结束时间必须大于开始时间')

    if request_user and getattr(request_user, 'is_authenticated', False):
        payload['admin_id'] = request_user.id

    return payload


def _apply_contract_customer_context(params, user, require_customer=True):
    """以客户主数据校验并补齐销售合同中的客户信息。"""
    normalized_params = params.copy()
    customer_id = safe_int(normalized_params.get('customer_id'), 0)
    if not customer_id:
        if require_customer:
            raise ValueError('请选择关联客户')
        return normalized_params
    try:
        context = get_business_context(user, 'customer', customer_id)
    except BusinessContextError as exc:
        raise ValueError(str(exc)) from exc
    customer = context['customer']
    supplied_name = str(normalized_params.get('customer') or '').strip()
    if supplied_name and supplied_name != customer['name']:
        raise ValueError('客户信息不一致，请重新选择客户')
    normalized_params['customer_id'] = str(customer['id'])
    normalized_params['customer'] = customer['name']
    for field, context_field in (
            ('contact_name', 'contact_name'),
            ('contact_mobile', 'contact_mobile'),
            ('contact_address', 'address')):
        if not str(normalized_params.get(field) or '').strip():
            normalized_params[field] = customer[context_field]
    return normalized_params


def _get_contract_form_context(contract=None, category_id='', customer_context=None):
    """生成新增和编辑销售合同共用的表单初始值。"""
    contract_data = {}
    if contract:
        contract_data = {
            'code': contract.code or '',
            'name': contract.name or '',
            'cate_id': contract.cate_id or 0,
            'types': contract.types or 1,
            'subject_id': contract.subject_id or '',
            'customer_id': contract.customer_id or 0,
            'customer': contract.customer or '',
            'contact_name': contract.contact_name or '',
            'contact_mobile': contract.contact_mobile or '',
            'contact_address': contract.contact_address or '',
            'cost': str(contract.cost or ''),
            'is_tax': contract.is_tax or 0,
            'sign_time': timestamp_to_date(contract.sign_time, '%Y-%m-%d %H:%M:%S') if contract.sign_time else '',
            'start_time': timestamp_to_date(contract.start_time, '%Y-%m-%d %H:%M:%S') if contract.start_time else '',
            'end_time': timestamp_to_date(contract.end_time, '%Y-%m-%d %H:%M:%S') if contract.end_time else '',
            'content': contract.content or '',
            'remark': contract.remark or '',
        }

    if not contract and customer_context:
        customer = customer_context['customer']
        contract_data = {
            'customer_id': customer['id'],
            'customer': customer['name'],
            'contact_name': customer['contact_name'],
            'contact_mobile': customer['contact_mobile'],
            'contact_address': customer['address'],
        }
    return {
        'contract': contract,
        'category_id': category_id or contract_data.get('cate_id', ''),
        'default_contract_number': '',
        'contract_form_data': contract_data,
        'contract_form_data_json': json.dumps(contract_data, ensure_ascii=False),
    }


def _build_xlsx_response(title, headers, rows, filename_prefix):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as exc:
        raise RuntimeError('合同导出功能需要安装 openpyxl，请先安装项目依赖后再导出 Excel 文件') from exc

    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    header_fill = PatternFill('solid', fgColor='F2F2F2')
    header_font = Font(name='Arial', bold=True)
    body_font = Font(name='Arial')
    alignment = Alignment(vertical='center')
    ws.append(headers)
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = alignment
    for row in rows:
        ws.append(row)
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = body_font
            cell.alignment = alignment
    for column_cells in ws.columns:
        max_length = 0
        column_letter = column_cells[0].column_letter
        for cell in column_cells:
            value = '' if cell.value is None else str(cell.value)
            max_length = max(max_length, len(value))
        ws.column_dimensions[column_letter].width = min(max(max_length + 2, 12), 36)
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    filename = f'{filename_prefix}_{datetime.now().strftime("%Y%m%d%H%M%S")}.xlsx'
    response['Content-Disposition'] = f"attachment; filename*=UTF-8''{quote(filename)}"
    wb.save(response)
    return response


def _filter_contract_queryset(request, queryset, date_field_map=None):
    params = _get_request_params(request)
    code = params.get('code', '').strip()
    status = (params.get('status') or params.get('check_status') or '').strip()
    customer = params.get('customer', '').strip()
    keywords = params.get('keywords', '').strip()
    tab = params.get('tab', '').strip()
    uid = getattr(request.user, 'id', 0)
    tab_filter_map = {'1': ('admin_id', uid)}

    if code:
        queryset = queryset.filter(code__icontains=code)
    if status:
        queryset = queryset.filter(check_status=status)
    if customer:
        queryset = queryset.filter(customer__icontains=customer)
    if keywords:
        queryset = queryset.filter(Q(name__icontains=keywords) | Q(code__icontains=keywords))
    if params.get('types'):
        queryset = queryset.filter(types=params.get('types'))
    if params.get('cate_id'):
        queryset = queryset.filter(cate_id=params.get('cate_id'))

    if tab in tab_filter_map:
        field, value = tab_filter_map[tab]
        if value is not None:
            queryset = queryset.filter(**{field: value})
    elif tab in ('2', '3', '4') and uid:
        from apps.approval.services.business_approval import business_record_ids_for_scope
        scope = {'2': 'pending', '3': 'reviewed', '4': 'cc'}[tab]
        queryset = queryset.filter(pk__in=business_record_ids_for_scope(
            request.user, 'sales_contract', scope))
    elif tab == '0' and request.method == 'POST' and not params.get('uid'):
        if not request.user.has_perm('contract.admin'):
            queryset = queryset.filter(
                Q(admin_id=uid) | Q(check_uids__contains=str(uid))
            )

    if date_field_map:
        for param_name, field_name in date_field_map.items():
            date_range = params.get(param_name, '').strip()
            start_time, end_time = parse_date_range(date_range)
            if start_time and end_time:
                queryset = queryset.filter(**{f'{field_name}__range': (start_time, end_time)})

    for param_name, field_name in {'sign_time': 'sign_time', 'end_time': 'end_time'}.items():
        date_range = params.get(param_name, '').strip()
        if '~' in date_range:
            start, end = date_range.split('~', 1)
            try:
                start_time = int(datetime.strptime(start.strip(), '%Y-%m-%d').timestamp())
                end_time = int(datetime.strptime(end.strip(), '%Y-%m-%d').replace(hour=23, minute=59, second=59).timestamp())
                queryset = queryset.filter(**{f'{field_name}__range': (start_time, end_time)})
            except ValueError:
                pass

    return queryset


def _build_contract_export_rows(queryset, extra_columns=None):
    headers = ['ID', '合同编号', '合同名称', '客户名称', '合同金额', '审核状态', '签订时间', '开始时间', '结束时间', '创建时间']
    extra_columns = extra_columns or []
    headers.extend([column[0] for column in extra_columns])
    status_map = {0: '待审核', 1: '审核中', 2: '审核通过', 3: '审核不通过', 4: '撤销审核'}
    rows = []
    for contract in queryset:
        row = [
            contract.id,
            contract.code or '',
            contract.name or '',
            contract.customer or '',
            float(_to_decimal(contract.cost)),
            status_map.get(contract.check_status, contract.check_status),
            timestamp_to_date(contract.sign_time),
            timestamp_to_date(contract.start_time),
            timestamp_to_date(contract.end_time),
            _format_datetime_value(contract.create_time),
        ]
        for _, value_getter in extra_columns:
            row.append(value_getter(contract))
        rows.append(row)
    return headers, rows


def _filter_purchase_queryset(request, queryset):
    params = _get_request_params(request)
    code = params.get('code', '').strip()
    status = (params.get('status') or params.get('check_status') or '').strip()
    keywords = params.get('keywords', '').strip()
    project_id = safe_int(params.get('project_id'), 0)
    date_range = params.get('sign_date', '').strip() or params.get('date', '').strip()
    tab = params.get('tab', '').strip()
    uid = getattr(request.user, 'id', 0)
    tab_filter_map = {'1': ('admin_id', uid)}

    if code:
        queryset = queryset.filter(code__icontains=code)
    if status:
        queryset = queryset.filter(check_status=status)
    if keywords:
        queryset = queryset.filter(Q(name__icontains=keywords) | Q(code__icontains=keywords))
    if project_id > 0:
        queryset = queryset.filter(project_id=project_id)
    if tab in tab_filter_map:
        field, value = tab_filter_map[tab]
        if value is not None:
            queryset = queryset.filter(**{field: value})
    elif tab in ('2', '3', '4') and uid:
        from apps.approval.services.business_approval import business_record_ids_for_scope
        scope = {'2': 'pending', '3': 'reviewed', '4': 'cc'}[tab]
        queryset = queryset.filter(pk__in=business_record_ids_for_scope(
            request.user, 'purchase_contract', scope))
    if date_range and ' - ' in date_range:
        start_text, end_text = date_range.split(' - ', 1)
        try:
            start_date = datetime.strptime(start_text.strip(), '%Y-%m-%d').date()
            end_date = datetime.strptime(end_text.strip(), '%Y-%m-%d').date()
            queryset = queryset.filter(sign_time__range=(start_date, end_date))
        except ValueError:
            pass
    return queryset

try:
    FINANCE_MODULE_AVAILABLE = True
except ImportError:
    FINANCE_MODULE_AVAILABLE = False

try:
    CUSTOMER_MODULE_AVAILABLE = True
except ImportError:
    CUSTOMER_MODULE_AVAILABLE = False


# ==================== API ViewSets ====================

class ContractCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ContractCategory
        fields = [
            'id',
            'name',
            'code',
            'parent',
            'description',
            'template_path',
            'sort_order',
            'is_active',
            'created_at']


class ContractCatalogViewSet(viewsets.ModelViewSet):
    permission_classes = [RoleActionPermission]

    def perform_destroy(self, instance):
        _soft_delete_object(type(instance), instance.pk)


class ContractCategoryViewSet(ContractCatalogViewSet):
    role_resource = 'contract_category'
    queryset = ContractCategory.objects.filter(is_active=True)
    serializer_class = ContractCategorySerializer


class ProductCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = [
            'id',
            'name',
            'code',
            'parent',
            'description',
            'sort_order',
            'is_active',
            'created_at']


class ProductCategoryViewSet(ContractCatalogViewSet):
    role_resource = 'product'
    queryset = ProductCategory.objects.filter(is_active=True)
    serializer_class = ProductCategorySerializer


class ServiceCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceCategory
        fields = [
            'id',
            'name',
            'code',
            'parent',
            'description',
            'sort_order',
            'is_active',
            'created_at']


class ServiceCategoryViewSet(ContractCatalogViewSet):
    role_resource = 'service'
    queryset = ServiceCategory.objects.filter(is_active=True)
    serializer_class = ServiceCategorySerializer


class ProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = Product
        fields = [
            'id',
            'code',
            'category',
            'category_name',
            'name',
            'specs',
            'unit',
            'price',
            'remark',
            'create_time',
            'update_time',
            'delete_time']


class ProductViewSet(ContractCatalogViewSet):
    role_resource = 'product'
    queryset = Product.objects.filter(delete_time__isnull=True)
    serializer_class = ProductSerializer


class ServiceSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = Service
        extra_kwargs = {'code': {'required': False, 'allow_blank': True}}
        fields = [
            'id',
            'code',
            'name',
            'category',
            'category_name',
            'unit',
            'price',
            'duration',
            'description',
            'requirements',
            'is_active',
            'created_at']


class ServiceViewSet(ContractCatalogViewSet):
    role_resource = 'service'
    queryset = Service.objects.filter(is_active=True)
    serializer_class = ServiceSerializer


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        extra_kwargs = {'code': {'required': False, 'allow_blank': True}}
        fields = [
            'id',
            'name',
            'code',
            'contact_person',
            'contact_phone',
            'contact_email',
            'address',
            'tax_number',
            'bank_account',
            'bank_name',
            'license_file',
            'payment_method',
            'preferred_logistics',
            'preferred_routes',
            'credit_level',
            'business_scope',
            'is_active',
            'created_at']

    def validate(self, attrs):
        if self.instance is None:
            errors = {
                field: '新建供应商必须填写此项'
                for field in ('payment_method', 'preferred_logistics', 'preferred_routes')
                if not attrs.get(field)
            }
            if not attrs.get('license_file'):
                errors['license_file'] = '新建供应商必须上传营业执照'
            if errors:
                raise serializers.ValidationError(errors)
        return attrs


class SupplierLicenseView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request, id):
        supplier = get_object_or_404(Supplier, pk=id)
        if not supplier.license_file:
            raise Http404('营业执照不存在')
        supplier.license_file.open('rb')
        return FileResponse(supplier.license_file, as_attachment=True)


class SupplierViewSet(ContractCatalogViewSet):
    role_resource = 'supplier'
    queryset = Supplier.objects.filter(is_active=True)
    serializer_class = SupplierSerializer


class PurchaseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseCategory
        extra_kwargs = {'code': {'required': False, 'allow_blank': True}}
        fields = [
            'id',
            'name',
            'code',
            'parent',
            'description',
            'sort_order',
            'is_active',
            'created_at']


class PurchaseCategoryViewSet(ContractCatalogViewSet):
    role_resource = 'purchase_category'
    queryset = PurchaseCategory.objects.filter(is_active=True)
    serializer_class = PurchaseCategorySerializer


class PurchaseItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseItem
        extra_kwargs = {'code': {'required': False, 'allow_blank': True}}
        fields = [
            'id',
            'name',
            'code',
            'category',
            'specification',
            'unit',
            'reference_price',
            'supplier',
            'description',
            'is_active',
            'created_at']


class PurchaseItemViewSet(ContractCatalogViewSet):
    role_resource = 'purchase_item'
    queryset = PurchaseItem.objects.filter(is_active=True)
    serializer_class = PurchaseItemSerializer


class ProductView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        if _is_data_request(request):
            return self.get_data_list(request)
        return render(request, 'contract/product_list.html', self.get_context_data())

    def get_context_data(self):
        return _build_list_context(
            '产品管理',
            '添加产品',
            'contract:product_datalist',
            'contract:product_add',
            'contract:product_edit',
            'product'
        )

    def get_data_list(self, request):
        params = _get_request_params(request)
        queryset = Product.objects.select_related('category').filter(delete_time__isnull=True)

        search = params.get('search') or params.get('keywords')
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search) |
                Q(code__icontains=search)
            )

        if 'category_id' in params:
            queryset = queryset.filter(category_id=params['category_id'])

        page = safe_int(params.get('page'), 1)
        limit = safe_int(params.get('limit'), CommonConstant.DEFAULT_PAGE_SIZE)
        order_by = params.get('order_field', '-id')

        paginator = Paginator(queryset.order_by(order_by), limit)
        page_obj = paginator.get_page(page)

        data = []
        for product in page_obj:
            data.append({
                'id': product.id,
                'name': product.name or '',
                'code': product.code or '',
                'category': product.category.name if product.category else '',
                'specification': product.specs or '',
                'unit': product.unit or '',
                'price': str(product.price) if product.price else '0',
                'sort_order': 0,
                'is_active': True,
                'created_at': product.create_time.strftime('%Y-%m-%d %H:%M:%S') if product.create_time else ''
            })

        return JsonResponse({
            'code': 0,
            'msg': '',
            'count': paginator.count,
            'data': data
        })


class ProductAddView(BasicDataCreateView):
    form_class = ProductForm
    template_name = 'contract/product_form.html'
    log_label = '产品'
    save_error_message = '保存失败，请检查产品信息后重试'

    def get(self, request):
        from .models import generate_product_code

        form = self.form_class(initial={'code': generate_product_code()})
        return render(request, self.template_name, {'form': form, 'object': None})

    def _save_form(self, form, request=None):
        if not form.is_valid():
            return super()._save_form(form, request)

        try:
            obj = form.save(commit=False)
            if request and request.user.is_authenticated and not obj.admin_id:
                obj.admin = request.user
            obj.save()
            return JsonResponse({'code': 0, 'msg': '保存成功'})
        except Exception as e:
            logger.error(f'添加产品失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': '保存失败，请检查产品信息后重试'})


class ProductDetailView(BasicDataUpdateView):
    model = Product
    form_class = ProductForm
    template_name = 'contract/product_form.html'
    log_label = '产品'
    save_error_message = '保存失败，请检查产品信息后重试'


class ServicesView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        if _is_data_request(request):
            return self.get_data_list(request)
        return render(request, 'contract/service_list.html', self.get_context_data())

    def get_context_data(self):
        return _build_list_context(
            '服务管理',
            '添加服务',
            'contract:service_datalist',
            'contract:service_add',
            'contract:service_edit',
            'service'
        )

    def get_data_list(self, request):
        params = _get_request_params(request)
        queryset = Service.objects.select_related('category').filter(is_active=True)

        search = params.get('search') or params.get('keywords')
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(code__icontains=search))

        page = safe_int(params.get('page'), 1)
        limit = safe_int(params.get('limit'), CommonConstant.DEFAULT_PAGE_SIZE)

        paginator = Paginator(queryset.order_by('-created_at'), limit)
        page_obj = paginator.get_page(page)

        data = []
        for service in page_obj:
            data.append({
                'id': service.id,
                'name': service.name or '',
                'code': service.code or '',
                'price': str(service.price) if service.price else '0',
                'unit': service.unit or '',
                'category': service.category.name if service.category else '',
                'description': service.description or '',
                'sort_order': 0,
                'is_active': bool(service.is_active),
                'created_at': service.created_at.strftime('%Y-%m-%d %H:%M:%S') if service.created_at else ''
            })

        return JsonResponse({
            'code': 0,
            'msg': '',
            'count': paginator.count,
            'data': data
        })


class ServicesAddView(BasicDataCreateView):
    form_class = ServiceForm
    template_name = 'contract/service_form.html'
    log_label = '服务'
    page_title = '新增服务'
    save_error_message = '保存失败，请检查服务信息后重试'


class ServicesDetailView(BasicDataUpdateView):
    model = Service
    form_class = ServiceForm
    template_name = 'contract/service_form.html'
    log_label = '服务'
    page_title = '编辑服务'
    save_error_message = '保存失败，请检查服务信息后重试'


class PurchaseView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        if _is_data_request(request):
            return self.get_data_list(request)
        return render(
            request,
            'contract/purchase_list.html',
            {'initial_project_id': safe_int(request.GET.get('project_id'), 0)},
        )

    def get_data_list(self, request):
        params = _get_request_params(request)
        queryset = _filter_purchase_queryset(
            request,
            Purchase.objects.select_related('cate', 'project').filter(delete_time__isnull=True)
        )

        page = safe_int(params.get('page'), 1)
        limit = safe_int(params.get('limit'), CommonConstant.DEFAULT_PAGE_SIZE)

        paginator = Paginator(queryset.order_by('-create_time'), limit)
        page_obj = paginator.get_page(page)

        data = []
        for purchase in page_obj:
            can_approve = bool(
                purchase.approval_id and purchase.approval.tasks.filter(
                    handler=request.user, status='pending').exists())
            data.append({
                'id': purchase.id,
                'name': purchase.name or '',
                'code': purchase.code or '',
                'project_id': purchase.project_id or 0,
                'project_name': purchase.project.name if purchase.project else '',
                'category': purchase.cate.title if purchase.cate else '',
                'customer': '',
                'cost': str(purchase.amount or 0),
                'amount': str(purchase.amount or 0),
                'status': purchase.check_status,
                'check_status': purchase.check_status,
                'approval_id': purchase.approval_id or 0,
                'can_submit': purchase.check_status in (0, 3, 4),
                'can_approve': can_approve,
                'sign_time': purchase.sign_time.strftime('%Y-%m-%d') if purchase.sign_time else '',
                'start_time': purchase.start_time.strftime('%Y-%m-%d') if purchase.start_time else '',
                'end_time': purchase.end_time.strftime('%Y-%m-%d') if purchase.end_time else '',
                'create_time': _format_datetime_value(purchase.create_time),
            })

        return JsonResponse({
            'code': ApiResponseCode.CODE_SUCCESS,
            'msg': 'success',
            'count': paginator.count,
            'data': data
        })


class PurchaseAddView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        context = _get_purchase_form_context()
        project_id = safe_int(request.GET.get('project_id'), 0)
        if project_id > 0:
            context['selected_project_id'] = project_id
        return render(request, 'contract/purchase_add.html', context)

    def post(self, request):
        params = request.POST.dict()

        try:
            payload = _build_purchase_payload(params, request.user)
            Purchase.objects.create(**payload)
            logger.info(f"用户 {request.user.id} 添加了采购合同")
            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '添加成功'
            })
        except Exception as e:
            logger.error(f'添加采购合同失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '添加失败，请检查采购合同信息后重试'
            })


class PurchaseDetailView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request, id):
        purchase = get_object_or_404(Purchase, id=id, delete_time__isnull=True)
        return render(request,
                      'contract/purchase_add.html',
                      _get_purchase_form_context(purchase))


class PurchaseUpdateView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request, id):
        try:
            purchase = get_object_or_404(Purchase, id=id, delete_time__isnull=True)
            params = request.POST.dict()
            payload = _build_purchase_payload(params, request.user, require_all=False)
            if not payload:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '没有可更新的采购合同信息'
                })
            for field, value in payload.items():
                setattr(purchase, field, value)
            purchase.save()
            logger.info(f"用户 {request.user.id} 更新了采购合同: {id}")
            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '更新成功'
            })
        except Exception as e:
            logger.error(f'更新采购合同失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '更新失败，请检查采购合同信息后重试'
            })


class PurchaseDeleteView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        try:
            data = _parse_json_request(request)
            ids = _parse_int_ids(data.get('ids') or data.get('id'))
            if not ids:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '缺少采购ID'
                })
            updated_count = Purchase.objects.filter(
                id__in=ids,
                delete_time__isnull=True
            ).update(delete_time=timezone.now())
            if updated_count == 0:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '未找到可删除的采购记录'
                })
            logger.info(f"用户 {request.user.id} 删除了采购合同: {ids}")
            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '删除成功'
            })
        except Exception as e:
            logger.error(f'删除采购合同失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '删除失败，请确认采购合同状态后重试'
            })


class BusinessApprovalActionView(LoginRequiredMixin, View):
    business_type = ''
    model = None

    def post(self, request):
        from apps.approval.services.business_approval import (
            process_business_approval, submit_business_record)
        try:
            data = _parse_json_request(request)
            record_id = safe_int(data.get('id') or data.get('record_id'), 0)
            action = data.get('action', 'submit')
            record = get_object_or_404(self.model, pk=record_id)
            if action == 'submit':
                if getattr(record, 'admin_id', 0) != request.user.pk and not request.user.is_superuser:
                    raise PermissionError('仅记录创建人或管理员可以提交审批')
                approval = submit_business_record(record, self.business_type, request.user)
                message = '已提交审批'
            else:
                if not record.approval_id:
                    raise ValueError('该记录尚未提交审批')
                normalized = 'approve' if action in ('approve', 'approved') else 'reject'
                approval = process_business_approval(
                    record.approval, request.user, normalized,
                    str(data.get('comment') or data.get('notes') or ''))
                message = '审批已通过' if normalized == 'approve' else '审批已驳回'
            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': message,
                'approval_id': approval.pk,
                'approval_status': approval.status,
            })
        except (ValueError, PermissionError) as exc:
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR, 'msg': str(exc)
            }, status=400)


class SalesContractApprovalActionView(BusinessApprovalActionView):
    business_type = 'sales_contract'
    model = Contract


class PurchaseContractApprovalActionView(BusinessApprovalActionView):
    business_type = 'purchase_contract'
    model = Purchase


class ArchiveListView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        if _is_data_request(request):
            return self.get_data_list(request)
        return render(request, 'contract/archive_list.html')

    def get_data_list(self, request):
        page = safe_int(request.GET.get('page'), 1)
        limit = safe_int(
            request.GET.get('limit'),
            CommonConstant.DEFAULT_PAGE_SIZE)

        queryset = _filter_contract_queryset(
            request,
            Contract.objects.filter(
                delete_time=CommonConstant.DELETE_TIME_ZERO,
                archive_time__gt=CommonConstant.DELETE_TIME_ZERO
            ),
            {'archive_date': 'archive_time'}
        )

        paginator = Paginator(queryset.order_by('-archive_time'), limit)
        page_obj = paginator.get_page(page)

        data_list = []
        for contract in page_obj:
            data_list.append({
                'id': contract.id,
                'code': contract.code or '',
                'name': contract.name or '',
                'customer': contract.customer or '',
                'cost': str(contract.cost or 0),
                'archive_time': timestamp_to_date(contract.archive_time),
                'archive_uid': contract.archive_uid or '',
                'create_time': _format_datetime_value(contract.create_time)
            })

        return JsonResponse({
            'code': ApiResponseCode.CODE_SUCCESS,
            'msg': 'success',
            'count': paginator.count,
            'data': data_list
        })

    def post(self, request):
        return self.get_data_list(request)


class StopListView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        if _is_data_request(request):
            return self.get_data_list(request)
        return render(request, 'contract/terminate_list.html')

    def get_data_list(self, request):
        page = safe_int(request.GET.get('page'), 1)
        limit = safe_int(
            request.GET.get('limit'),
            CommonConstant.DEFAULT_PAGE_SIZE)

        queryset = _filter_contract_queryset(
            request,
            Contract.objects.filter(
                delete_time=CommonConstant.DELETE_TIME_ZERO,
                stop_time__gt=CommonConstant.DELETE_TIME_ZERO
            ),
            {'terminate_date': 'stop_time'}
        )

        paginator = Paginator(queryset.order_by('-stop_time'), limit)
        page_obj = paginator.get_page(page)

        data_list = []
        for contract in page_obj:
            data_list.append({
                'id': contract.id,
                'code': contract.code or '',
                'name': contract.name or '',
                'customer': contract.customer or '',
                'cost': str(contract.cost or 0),
                'stop_time': timestamp_to_date(contract.stop_time),
                'stop_uid': contract.stop_uid or '',
                'stop_remark': contract.stop_remark or '',
                'create_time': _format_datetime_value(contract.create_time)
            })

        return JsonResponse({
            'code': ApiResponseCode.CODE_SUCCESS,
            'msg': 'success',
            'count': paginator.count,
            'data': data_list
        })

    def post(self, request):
        return self.get_data_list(request)


class VoidListView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        if _is_data_request(request):
            return self.get_data_list(request)
        return render(request, 'contract/cancel_list.html')

    def get_data_list(self, request):
        page = safe_int(request.GET.get('page'), 1)
        limit = safe_int(
            request.GET.get('limit'),
            CommonConstant.DEFAULT_PAGE_SIZE)

        queryset = _filter_contract_queryset(
            request,
            Contract.objects.filter(
                delete_time=CommonConstant.DELETE_TIME_ZERO,
                void_time__gt=CommonConstant.DELETE_TIME_ZERO
            ),
            {'cancel_date': 'void_time'}
        )

        paginator = Paginator(queryset.order_by('-void_time'), limit)
        page_obj = paginator.get_page(page)

        data_list = []
        for contract in page_obj:
            data_list.append({
                'id': contract.id,
                'code': contract.code or '',
                'name': contract.name or '',
                'customer': contract.customer or '',
                'cost': str(contract.cost or 0),
                'void_time': timestamp_to_date(contract.void_time),
                'void_uid': contract.void_uid or '',
                'void_remark': contract.void_remark or '',
                'create_time': _format_datetime_value(contract.create_time)
            })

        return JsonResponse({
            'code': ApiResponseCode.CODE_SUCCESS,
            'msg': 'success',
            'count': paginator.count,
            'data': data_list
        })

    def post(self, request):
        return self.get_data_list(request)


class ContractView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        if _is_data_request(request):
            return self.get_data_list(request)
        return render(request, 'contract/sales_list.html')

    def get_data_list(self, request):
        page = safe_int(request.GET.get('page'), 1)
        limit = safe_int(
            request.GET.get('limit'),
            CommonConstant.DEFAULT_PAGE_SIZE)

        queryset = _filter_contract_queryset(
            request,
            _base_active_contract_queryset()
        )

        paginator = Paginator(queryset.order_by('-create_time'), limit)
        page_obj = paginator.get_page(page)

        data_list = []
        for contract in page_obj:
            can_approve = bool(
                contract.approval_id and contract.approval.tasks.filter(
                    handler=request.user, status='pending').exists())
            data_list.append({
                'id': contract.id,
                'code': contract.code or '',
                'name': contract.name or '',
                'customer': contract.customer or '',
                'cost': str(contract.cost or 0),
                'check_status': contract.check_status,
                'approval_id': contract.approval_id or 0,
                'can_submit': contract.check_status in (0, 3, 4),
                'can_approve': can_approve,
                'create_time': _format_datetime_value(contract.create_time),
                'sign_time': timestamp_to_date(contract.sign_time),
                'start_time': timestamp_to_date(contract.start_time),
                'end_time': timestamp_to_date(contract.end_time),
                'has_scan_file': bool(contract.scan_file),
                'scan_file_url': contract.scan_file.url if contract.scan_file else '',
                'scan_file_name': contract.scan_file_name,
            })

        return JsonResponse({
            'code': ApiResponseCode.CODE_SUCCESS,
            'msg': 'success',
            'count': paginator.count,
            'data': data_list
        })

    def post(self, request):
        return self.get_data_list(request)


class ContractAddView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        customer_context = None
        customer_id = request.GET.get('customer_id')
        if customer_id:
            try:
                customer_context = get_business_context(request.user, 'customer', customer_id)
            except BusinessContextError as exc:
                return JsonResponse({'code': ApiResponseCode.CODE_ERROR, 'msg': str(exc)}, status=400)
        return render(
            request,
            'contract/sales/add.html',
            _get_contract_form_context(
                category_id=request.GET.get('category_id', ''),
                customer_context=customer_context,
            ),
        )

    def post(self, request):
        try:
            params = _apply_contract_customer_context(
                request.POST.dict(), request.user, require_customer=False,
            )
            payload = _build_contract_payload(params, request.user)
            scan_file = _get_contract_scan_file(request)
            if scan_file:
                payload['scan_file'] = scan_file
            Contract.objects.create(**payload)
            logger.info(f"用户 {request.user.id} 添加了合同")
            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '添加成功'
            })
        except ValueError as e:
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': str(e)
            })
        except Exception as e:
            logger.error(f'添加合同失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '添加失败，请检查合同信息后重试'
            })


class ContractDetailView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request, id):
        contract = get_object_or_404(
            reviewable_contracts(request.user),
            id=id,
            delete_time=CommonConstant.DELETE_TIME_ZERO
        )
        return render(request, 'contract/view.html', {'contract': contract})


class ContractScanUploadView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request, id):
        contract = get_object_or_404(reviewable_contracts(request.user), id=id)
        try:
            scan_file = _get_contract_scan_file(request)
            if not scan_file:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '请选择要上传的合同扫描件'
                })

            contract.scan_file = scan_file
            contract.save(update_fields=['scan_file', 'update_time'])
            logger.info(f"用户 {request.user.id} 上传了合同扫描件: {id}")

            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '扫描件上传成功',
                'scan_file_url': contract.scan_file.url,
                'scan_file_name': contract.scan_file_name,
            })
        except ValueError as e:
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': str(e)
            })
        except Exception as e:
            logger.error(f'上传合同扫描件失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '扫描件上传失败，请稍后重试'
            })


class ContractUpdateView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request, id):
        contract = get_object_or_404(
            reviewable_contracts(request.user),
            id=id,
            delete_time=CommonConstant.DELETE_TIME_ZERO
        )
        return render(request, 'contract/sales/add.html', _get_contract_form_context(contract))

    def post(self, request, id):
        contract = get_object_or_404(reviewable_contracts(request.user), id=id)
        try:
            data = _parse_json_request(request)
            if not data:
                data = request.POST.dict()
            params = _apply_contract_customer_context(
                data,
                request.user,
                require_customer=bool(data.get('customer_id')),
            )
            payload = _build_contract_payload(params, request.user, require_all=False)
            scan_file = _get_contract_scan_file(request)
            if scan_file:
                payload['scan_file'] = scan_file

            if not payload:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '没有可更新的合同信息'
                })

            for key, value in payload.items():
                setattr(contract, key, value)

            contract.save()
            logger.info(f"用户 {request.user.id} 更新了合同: {id}")

            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '更新成功',
                'scan_file_url': contract.scan_file.url if contract.scan_file else '',
                'scan_file_name': contract.scan_file_name,
            })
        except ValueError as e:
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': str(e)
            })
        except Exception as e:
            logger.error(f'更新合同失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '更新失败，请检查合同信息后重试'
            })


class ContractDeleteView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        try:
            data = _parse_json_request(request)
            ids = _parse_int_ids(data.get('ids') or data.get('id'))

            if not ids:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '缺少合同ID'
                })

            current_time = int(time.time())
            visible = reviewable_contracts(request.user).filter(id__in=ids)
            if visible.count() != len(set(ids)):
                return JsonResponse({'code': 404, 'msg': '合同不存在或不在可操作范围内'}, status=404)
            updated_count = visible.update(delete_time=current_time)

            if updated_count == 0:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '未找到可删除的合同记录'
                })

            logger.info(f"用户 {request.user.id} 删除了合同: {ids}")

            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '删除成功'
            })
        except Exception as e:
            logger.error(f'删除合同失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '删除失败，请确认合同状态后重试'
            })


class ContractExportView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request, export_type='sales'):
        if export_type == 'sales':
            queryset = _base_active_contract_queryset()
        else:
            queryset = Contract.objects.filter(delete_time=CommonConstant.DELETE_TIME_ZERO)
        title = '销售合同'
        filename_prefix = '销售合同'
        extra_columns = []
        date_field_map = None

        if export_type == 'archive':
            queryset = queryset.filter(archive_time__gt=CommonConstant.DELETE_TIME_ZERO)
            title = '归档合同'
            filename_prefix = '归档合同'
            date_field_map = {'archive_date': 'archive_time'}
            extra_columns = [
                ('归档时间', lambda contract: timestamp_to_date(contract.archive_time)),
                ('归档人ID', lambda contract: contract.archive_uid or '')
            ]
        elif export_type == 'terminate':
            queryset = queryset.filter(stop_time__gt=CommonConstant.DELETE_TIME_ZERO)
            title = '终止合同'
            filename_prefix = '终止合同'
            date_field_map = {'terminate_date': 'stop_time'}
            extra_columns = [
                ('终止时间', lambda contract: timestamp_to_date(contract.stop_time)),
                ('终止人ID', lambda contract: contract.stop_uid or ''),
                ('终止原因', lambda contract: contract.stop_remark or '')
            ]
        elif export_type == 'cancel':
            queryset = queryset.filter(void_time__gt=CommonConstant.DELETE_TIME_ZERO)
            title = '作废合同'
            filename_prefix = '作废合同'
            date_field_map = {'cancel_date': 'void_time'}
            extra_columns = [
                ('作废时间', lambda contract: timestamp_to_date(contract.void_time)),
                ('作废人ID', lambda contract: contract.void_uid or ''),
                ('作废原因', lambda contract: contract.void_remark or '')
            ]

        queryset = _filter_contract_queryset(request, queryset, date_field_map).order_by('-create_time')
        headers, rows = _build_contract_export_rows(queryset, extra_columns)
        return _build_xlsx_response(title, headers, rows, filename_prefix)


class PurchaseExportView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        queryset = _filter_purchase_queryset(
            request,
            Purchase.objects.select_related('cate').filter(delete_time__isnull=True)
        ).order_by('-create_time')
        headers = ['ID', '采购编号', '采购名称', '采购分类', '采购金额', '审核状态', '签订日期', '开始日期', '结束日期', '创建时间']
        status_map = {0: '待审核', 1: '审核中', 2: '审核通过', 3: '审核不通过', 4: '撤销审核'}
        rows = []
        for purchase in queryset:
            rows.append([
                purchase.id,
                purchase.code or '',
                purchase.name or '',
                purchase.cate.title if purchase.cate else '',
                float(_to_decimal(purchase.amount)),
                status_map.get(purchase.check_status, purchase.check_status),
                purchase.sign_time.strftime('%Y-%m-%d') if purchase.sign_time else '',
                purchase.start_time.strftime('%Y-%m-%d') if purchase.start_time else '',
                purchase.end_time.strftime('%Y-%m-%d') if purchase.end_time else '',
                _format_datetime_value(purchase.create_time),
            ])
        return _build_xlsx_response('采购合同', headers, rows, '采购合同')


class ContractArchiveView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request, action=None):
        try:
            data, contract = _parse_contract_operation_request(request, action)
            action = data.get('action', 'archive')

            if action not in ['archive', 'unarchive']:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '无效的归档操作'
                })

            current_time = int(time.time())

            if action == 'archive':
                contract.archive_time = current_time
                contract.archive_uid = request.user.id
                msg = '归档成功'
            else:
                contract.archive_time = 0
                contract.archive_uid = 0
                msg = '取消归档成功'

            contract.save()
            logger.info(
                f"用户 {request.user.id} 对合同 {contract.id} 执行了{action}操作")

            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': msg
            })
        except Exception as e:
            logger.error(f'归档操作失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '归档操作失败，请确认合同状态后重试'
            })


class ContractTerminateView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        try:
            data, contract = _parse_contract_operation_request(request)
            remark = data.get('remark', '')

            if contract.stop_time and contract.stop_time > CommonConstant.DELETE_TIME_ZERO:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '合同已终止'
                })

            contract.stop_time = int(time.time())
            contract.stop_uid = request.user.id
            contract.stop_remark = remark
            contract.save()

            logger.info(f"用户 {request.user.id} 终止了合同: {contract.id}")

            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '终止成功'
            })
        except Exception as e:
            logger.error(f'终止合同失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '终止操作失败，请确认合同状态后重试'
            })


class ContractCancelView(LoginRequiredMixin, View):
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def post(self, request):
        try:
            data, contract = _parse_contract_operation_request(request)
            remark = data.get('remark', '')

            if contract.void_time and contract.void_time > CommonConstant.DELETE_TIME_ZERO:
                return JsonResponse({
                    'code': ApiResponseCode.CODE_ERROR,
                    'msg': '合同已作废'
                })

            contract.void_time = int(time.time())
            contract.void_uid = request.user.id
            contract.void_remark = remark
            contract.save()

            logger.info(f"用户 {request.user.id} 作废了合同: {contract.id}")

            return JsonResponse({
                'code': ApiResponseCode.CODE_SUCCESS,
                'msg': '作废成功'
            })
        except Exception as e:
            logger.error(f'作废合同失败: {str(e)}', exc_info=True)
            return JsonResponse({
                'code': ApiResponseCode.CODE_ERROR,
                'msg': '作废操作失败，请确认合同状态后重试'
            })




class ContractCategoryChildrenView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request, parent_id=None):
        try:
            if parent_id is None or parent_id == '0':
                categories = ContractCategory.objects.filter(
                    parent__isnull=True,
                    is_active=True
                ).order_by('sort_order', 'id')
            else:
                categories = ContractCategory.objects.filter(
                    parent_id=parent_id,
                    is_active=True
                ).order_by('sort_order', 'id')

            data = []
            for category in categories:
                has_children = ContractCategory.objects.filter(
                    parent_id=category.id,
                    is_active=True
                ).exists()

                data.append({
                    'id': category.id,
                    'name': category.name,
                    'code': category.code,
                    'has_children': has_children
                })

            return JsonResponse({
                'code': 0,
                'msg': '',
                'data': data
            })

        except Exception as e:
            logger.error(f'获取合同分类失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': '获取分类失败，请刷新页面后重试'})


class ContractCategoryView(BasicDataListView):
    model = ContractCategory
    template_name = 'contract/contract_category_list.html'
    page_title = '合同分类管理'
    add_button_label = '添加分类'
    list_url_name = 'contract:contract_category_datalist'
    add_url_name = 'contract:contract_category_add'
    edit_url_name = 'contract:contract_category_edit'
    delete_model_name = 'contract_category'
    formatter = staticmethod(lambda category: {
        'id': category.id,
        'name': category.name,
        'code': category.code,
        'parent': category.parent.name if category.parent else '',
        'description': category.description or '',
        'template_path': category.template_path or '',
        'sort_order': category.sort_order or 0,
        'is_active': bool(category.is_active),
        'created_at': category.created_at.strftime('%Y-%m-%d %H:%M:%S') if category.created_at else ''
    })


class ContractCategoryAddView(BasicDataCreateView):
    form_class = ContractCategoryForm
    template_name = 'contract/contract_category_form.html'
    log_label = '合同分类'
    save_error_message = '保存失败，请检查合同分类信息后重试'


class ContractCategoryEditView(BasicDataUpdateView):
    model = ContractCategory
    form_class = ContractCategoryForm
    template_name = 'contract/contract_category_form.html'
    log_label = '合同分类'
    save_error_message = '保存失败，请检查合同分类信息后重试'


class ProductCategoryView(BasicDataListView):
    model = ProductCategory
    template_name = 'contract/category_management_list.html'
    page_title = '产品分类管理'
    add_button_label = '添加分类'
    list_url_name = 'contract:product_category_datalist'
    add_url_name = 'contract:product_category_add'
    edit_url_name = 'contract:product_category_edit'
    delete_model_name = 'product_category'
    formatter = staticmethod(lambda cate: {
        'id': cate.id,
        'name': cate.name,
        'code': cate.code,
        'parent': cate.parent.name if cate.parent else '',
        'description': cate.description or '',
        'sort_order': cate.sort_order or 0,
        'is_active': bool(cate.is_active),
        'created_at': cate.created_at.strftime('%Y-%m-%d %H:%M:%S') if cate.created_at else ''
    })


class ProductCategoryAddView(BasicDataCreateView):
    form_class = ProductCategoryForm
    template_name = 'contract/product_category_form.html'
    log_label = '产品分类'
    save_error_message = '保存失败，请检查产品分类信息后重试'

    def get(self, request):
        from .models import generate_product_category_code

        form = self.form_class(initial={'code': generate_product_category_code()})
        return render(request, self.template_name, {'form': form, 'object': None})


class ProductCategoryEditView(BasicDataUpdateView):
    model = ProductCategory
    form_class = ProductCategoryForm
    template_name = 'contract/product_category_form.html'
    log_label = '产品分类'
    save_error_message = '保存失败，请检查产品分类信息后重试'


class ServiceCategoryView(BasicDataListView):
    model = ServiceCategory
    template_name = 'contract/category_management_list.html'
    page_title = '服务分类管理'
    add_button_label = '添加分类'
    list_url_name = 'contract:service_category_datalist'
    add_url_name = 'contract:service_category_add'
    edit_url_name = 'contract:service_category_edit'
    delete_model_name = 'service_category'
    formatter = staticmethod(lambda cate: {
        'id': cate.id,
        'name': cate.name,
        'code': cate.code,
        'parent': cate.parent.name if cate.parent else '',
        'description': cate.description or '',
        'sort_order': cate.sort_order or 0,
        'is_active': bool(cate.is_active),
        'created_at': cate.created_at.strftime('%Y-%m-%d %H:%M:%S') if cate.created_at else ''
    })


class ServiceCategoryAddView(BasicDataCreateView):
    form_class = ServiceCategoryForm
    template_name = 'contract/service_category_form.html'
    log_label = '服务分类'
    save_error_message = '保存失败，请检查服务分类信息后重试'


class ServiceCategoryEditView(BasicDataUpdateView):
    model = ServiceCategory
    form_class = ServiceCategoryForm
    template_name = 'contract/service_category_form.html'
    log_label = '服务分类'
    save_error_message = '保存失败，请检查服务分类信息后重试'


class SupplierView(BasicDataListView):
    model = Supplier
    template_name = 'contract/supplier_list.html'
    page_title = '供应商管理'
    add_button_label = '添加供应商'
    list_url_name = 'contract:supplier_datalist'
    add_url_name = 'contract:supplier_add'
    edit_url_name = 'contract:supplier_edit'
    delete_model_name = 'supplier'
    search_fields = ['name', 'code', 'contact_person']
    formatter = staticmethod(lambda supplier: {
        'id': supplier.id,
        'name': supplier.name or '',
        'code': supplier.code or '',
        'contact': supplier.contact_person or '',
        'contact_person': supplier.contact_person or '',
        'phone': supplier.contact_phone or '',
        'contact_phone': supplier.contact_phone or '',
        'email': supplier.contact_email or '',
        'address': supplier.address or '',
        'sort_order': 0,
        'is_active': bool(supplier.is_active),
        'created_at': supplier.created_at.strftime('%Y-%m-%d %H:%M:%S') if supplier.created_at else ''
    })


class SupplierAddView(BasicDataCreateView):
    form_class = SupplierForm
    template_name = 'contract/supplier_form.html'
    log_label = '供应商'
    page_title = '新增供应商'
    save_error_message = '保存失败，请检查供应商信息后重试'


class SupplierEditView(BasicDataUpdateView):
    model = Supplier
    form_class = SupplierForm
    template_name = 'contract/supplier_form.html'
    log_label = '供应商'
    page_title = '编辑供应商'
    save_error_message = '保存失败，请检查供应商信息后重试'


class SupplierFrameworkContractListView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request):
        contracts = SupplierFrameworkContract.objects.select_related('supplier', 'owner').prefetch_related('revisions')
        if not _is_logistics_manager(request.user):
            contracts = contracts.filter(owner=request.user)
        if request.GET.get('search'):
            contracts = contracts.filter(Q(name__icontains=request.GET['search']) | Q(supplier__name__icontains=request.GET['search']))
        rows = [{
            'id': item.id, 'supplier': item.supplier.name, 'name': item.name,
            'type': item.get_contract_type_display(), 'status': item.get_status_display(), 'status_code': item.status,
            'owner': item.owner.get_full_name() or item.owner.username,
            'start_date': item.start_date.isoformat() if item.start_date else '',
            'end_date': item.end_date.isoformat() if item.end_date else '',
            'expired': bool(item.end_date and item.end_date <= framework_expiry_cutoff()),
            'can_edit': item.status != 'pending',
            'can_submit': item.owner_id == request.user.pk and item.status in ('draft', 'rejected'),
            'can_approve': bool(item.approval_id and item.status == 'pending' and item.approval.tasks.filter(handler=request.user, status='pending').exists()),
            'revisions': _framework_revision_rows(item),
            'approved_file': reverse('contract:supplier_framework_final_download', args=[item.id]) if item.approved_file and item.status == 'approved' else '',
        } for item in contracts.order_by('end_date', 'id')]
        if _is_data_request(request):
            return JsonResponse({'code': 0, 'count': len(rows), 'data': rows})
        return render(request, 'contract/supplier_framework_contract_list.html', {'contracts': rows})


class SupplierFrameworkContractCreateView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request):
        return render(request, 'contract/supplier_framework_contract_form.html', {'form': SupplierFrameworkContractForm()})

    def post(self, request):
        form = SupplierFrameworkContractForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, 'contract/supplier_framework_contract_form.html', {'form': form}, status=400)
        try:
            upload, content = _framework_revision_content(form.cleaned_data)
        except ValueError as exc:
            form.add_error(None, str(exc))
            return render(request, 'contract/supplier_framework_contract_form.html', {'form': form}, status=400)
        with transaction.atomic():
            contract = form.save(commit=False)
            contract.owner = request.user
            contract.save()
            SupplierFrameworkContractRevision.objects.create(
                contract=contract, version=1, file=upload, content=content,
                change_notes=form.cleaned_data['change_notes'], created_by=request.user,
            )
        return redirect('contract:supplier_framework_contracts')


class SupplierFrameworkContractRevisionView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request, id):
        contract = get_object_or_404(SupplierFrameworkContract, pk=id)
        if contract.owner_id != request.user.pk and not _is_logistics_manager(request.user):
            raise Http404('合同不存在')
        latest = contract.revisions.first()
        form = SupplierFrameworkRevisionForm(initial={'content': latest.content if latest else '', 'change_notes': ''})
        return render(request, 'contract/supplier_framework_contract_form.html', {'form': form, 'contract': contract})

    def post(self, request, id):
        contract = get_object_or_404(SupplierFrameworkContract, pk=id)
        if contract.owner_id != request.user.id and not _is_logistics_manager(request.user):
            return JsonResponse({'code': 1, 'msg': '仅经办人或物流经理可上传修订版本'}, status=403)
        form = SupplierFrameworkRevisionForm(request.POST, request.FILES)
        if not form.is_valid():
            return JsonResponse({'code': 1, 'msg': '请检查修订内容', 'errors': form.errors}, status=400)
        try:
            upload, content = _framework_revision_content(form.cleaned_data)
        except ValueError as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)}, status=400)
        with transaction.atomic():
            contract = SupplierFrameworkContract.objects.select_for_update().get(pk=id)
            if contract.status == 'pending':
                return JsonResponse({'code': 1, 'msg': '审批中的合同请先退回再修订'}, status=400)
            version = (contract.revisions.order_by('-version').values_list('version', flat=True).first() or 0) + 1
            SupplierFrameworkContractRevision.objects.create(contract=contract, version=version, file=upload, content=content, change_notes=form.cleaned_data['change_notes'], created_by=request.user)
            contract.status = SupplierFrameworkContract.STATUS_DRAFT
            contract.approval = None
            contract.approved_file = ''
            contract.save(update_fields=['status', 'approval', 'approved_file', 'updated_at'])
        return JsonResponse({'code': 0, 'msg': '修订版本已保存，可继续协商或提交审批', 'version': version})


class SupplierFrameworkContractApprovalView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def post(self, request, id):
        from apps.approval.services.business_approval import submit_business_record, process_business_approval
        contract = get_object_or_404(SupplierFrameworkContract, pk=id)
        action = request.POST.get('action', 'submit')
        try:
            with transaction.atomic():
                contract = SupplierFrameworkContract.objects.select_for_update().get(pk=id)
                if action == 'submit':
                    if contract.owner_id != request.user.id and not request.user.is_superuser:
                        return JsonResponse({'code': 1, 'msg': '仅经办人可提交审批'}, status=403)
                    if not contract.revisions.exists():
                        return JsonResponse({'code': 1, 'msg': '请先上传合同文件'}, status=400)
                    if contract.status not in ('draft', 'rejected'):
                        raise ValueError('当前状态不允许提交审批')
                    if not contract.start_date or not contract.end_date or contract.end_date < contract.start_date:
                        raise ValueError('请补全有效的合同生效及到期日期')
                    revision = contract.revisions.first()
                    approval = submit_business_record(revision, 'logistics_supplier_contract', request.user)
                elif action in ('approve', 'reject'):
                    if not _is_logistics_manager(request.user):
                        return JsonResponse({'code': 1, 'msg': '仅物流经理可处理该审批'}, status=403)
                    if contract.status != 'pending' or not contract.approval_id:
                        raise ValueError('当前合同未在审批中')
                    approval = contract.approval
                    revision = approval.supplier_framework_revision
                    final_file = request.FILES.get('approved_file')
                    if action == 'approve' and not final_file:
                        return JsonResponse({'code': 1, 'msg': '审批通过时必须上传已盖章/加密的最终文件'}, status=400)
                    if final_file and final_file.size > 20 * 1024 * 1024:
                        return JsonResponse({'code': 1, 'msg': '最终文件不能超过20MB'}, status=400)
                    if final_file:
                        if not approval.tasks.filter(handler=request.user, status='pending').exists():
                            raise PermissionError('当前用户没有待处理审批任务')
                        revision.approved_file = final_file
                        revision.save(update_fields=['approved_file'])
                    process_business_approval(approval, request.user, action, (request.POST.get('comment') or '').strip())
                    contract.refresh_from_db()
                    return JsonResponse({'code': 0, 'msg': '审批已处理'})
                else:
                    return JsonResponse({'code': 1, 'msg': '无效操作'}, status=400)
                contract.approval = approval
                contract.status = SupplierFrameworkContract.STATUS_PENDING
                contract.save(update_fields=['approval', 'status', 'updated_at'])
            return JsonResponse({'code': 0, 'msg': '已提交物流经理审批'})
        except (PermissionError, ValueError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)}, status=400)


class SupplierFrameworkContractFileView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request, id):
        revision = get_object_or_404(SupplierFrameworkContractRevision, pk=id)
        if revision.contract.owner_id != request.user.id and not _is_logistics_manager(request.user):
            raise Http404('文件不存在')
        revision.file.open('rb')
        return FileResponse(revision.file, as_attachment=True)


class SupplierFrameworkFinalFileView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request, id):
        contract = get_object_or_404(SupplierFrameworkContract, pk=id, status=SupplierFrameworkContract.STATUS_APPROVED)
        if contract.owner_id != request.user.id and not _is_logistics_manager(request.user):
            raise Http404('文件不存在')
        if not contract.approved_file:
            raise Http404('审批盖章版尚未归档')
        contract.approved_file.open('rb')
        return FileResponse(contract.approved_file, as_attachment=True)


def _is_logistics_manager(user):
    return bool(user.is_superuser or user.groups.filter(name='物流经理').exists())


def _framework_revision_content(cleaned):
    upload = cleaned.get('file')
    content = cleaned.get('content') or ''
    if upload:
        from .contract_review_service import parse_contract_file
        content = parse_contract_file(upload)
        upload.seek(0)
    if not content.strip():
        raise ValueError('未识别到协议正文，请填写正文或上传清晰的文件后重试')
    if len(content) > 200000:
        raise ValueError('协议正文不能超过20万字')
    return upload or ContentFile(content.encode('utf-8'), name='agreement.txt'), content


def _framework_revision_rows(contract):
    revisions = list(contract.revisions.all())
    previous = ''
    rows = []
    for revision in reversed(revisions):
        diff = list(difflib.ndiff(previous.splitlines(), revision.content.splitlines()))
        rows.append({
            'version': revision.version,
            'notes': revision.change_notes,
            'content': revision.content,
            'diff': [{'kind': line[:2].strip() or 'same', 'text': line[2:]} for line in diff if not line.startswith('? ')],
            'url': reverse('contract:supplier_framework_revision_download', args=[revision.id]),
            'edit_url': reverse('contract:supplier_framework_contract_revision', args=[contract.id]),
        })
        previous = revision.content
    return list(reversed(rows))


class PurchaseCategoryView(BasicDataListView):
    model = PurchaseCategory
    template_name = 'contract/category_management_list.html'
    page_title = '采购分类管理'
    add_button_label = '添加分类'
    list_url_name = 'contract:purchase_category_datalist'
    add_url_name = 'contract:purchase_category_add'
    edit_url_name = 'contract:purchase_category_edit'
    delete_model_name = 'purchase_category'
    formatter = staticmethod(lambda cate: {
        'id': cate.id,
        'name': cate.name or '',
        'code': cate.code or '',
        'parent': cate.parent.name if cate.parent else '',
        'description': cate.description or '',
        'sort_order': cate.sort_order or 0,
        'is_active': bool(cate.is_active),
        'created_at': cate.created_at.strftime('%Y-%m-%d %H:%M:%S') if cate.created_at else ''
    })


class PurchaseCategoryAddView(BasicDataCreateView):
    form_class = PurchaseCategoryForm
    template_name = 'contract/purchase_category_form.html'
    log_label = '采购分类'
    page_title = '新增采购分类'
    save_error_message = '保存失败，请检查采购分类信息后重试'


class PurchaseCategoryEditView(BasicDataUpdateView):
    model = PurchaseCategory
    form_class = PurchaseCategoryForm
    template_name = 'contract/purchase_category_form.html'
    log_label = '采购分类'
    page_title = '编辑采购分类'
    save_error_message = '保存失败，请检查采购分类信息后重试'


class PurchaseItemView(BasicDataListView):
    model = PurchaseItem
    template_name = 'contract/purchase_item_list.html'
    page_title = '采购项目管理'
    add_button_label = '添加采购项目'
    list_url_name = 'contract:purchase_item_datalist'
    add_url_name = 'contract:purchase_item_add'
    edit_url_name = 'contract:purchase_item_edit'
    delete_model_name = 'purchase_item'
    select_related = ['category', 'supplier']
    formatter = staticmethod(lambda item: {
        'id': item.id,
        'name': item.name or '',
        'code': item.code or '',
        'category': item.category.name if item.category else '',
        'specification': item.specification or '',
        'description': item.description or '',
        'unit': item.unit or '',
        'reference_price': str(item.reference_price) if item.reference_price else '0',
        'supplier': item.supplier.name if item.supplier else '',
        'sort_order': 0,
        'is_active': bool(item.is_active),
        'created_at': item.created_at.strftime('%Y-%m-%d %H:%M:%S') if item.created_at else ''
    })


class PurchaseItemAddView(BasicDataCreateView):
    form_class = PurchaseItemForm
    template_name = 'contract/purchase_item_form.html'
    log_label = '采购项目'
    page_title = '新增采购项目'
    save_error_message = '保存失败，请检查采购项目信息后重试'


class PurchaseItemEditView(BasicDataUpdateView):
    model = PurchaseItem
    form_class = PurchaseItemForm
    template_name = 'contract/purchase_item_form.html'
    log_label = '采购项目'
    page_title = '编辑采购项目'
    save_error_message = '保存失败，请检查采购项目信息后重试'


class ServiceListView(ServicesView):
    pass


class ServiceListAddView(ServicesAddView):
    pass


class ServiceListEditView(ServicesDetailView):
    pass
