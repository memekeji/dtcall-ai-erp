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
from .custom_fields import _display_customer_custom_field_value, _get_customer_custom_field_post_value, _get_customer_list_column_settings, _get_selected_auto_create_targets, _parse_customer_list_field_value, _prepare_customer_custom_fields
from .exports import _get_customer_import_field_definitions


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


