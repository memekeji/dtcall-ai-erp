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

