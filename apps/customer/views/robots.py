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
