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
from .custom_fields import _field_management_url, _get_selected_auto_create_targets, _is_embedded_field_management_request


ORDER_REMINDER_CHANNELS = frozenset({'email', 'sms'})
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
@login_required
def order_field_list_data(request):
    """订单字段列表数据API"""
    from ..models import OrderField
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
        from ..models import OrderField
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
        from ..models import OrderField
        field = OrderField.objects.get(id=pk)
        field.delete()
        
        return JsonResponse({'code': 0, 'msg': '删除成功'})
        
    except OrderField.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '字段不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})

@login_required
def order_field_sync(request):
    """同步订单字段配置"""
    from django.http import JsonResponse
    from ..models import OrderField, CustomerOrder, CustomerOrderCustomFieldValue
    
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


