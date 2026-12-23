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

import apps.customer.views as _package_views
from ._logging import logger
from .contacts import _has_contact_channel
from .public_profile import _is_generated_spider_remark, _is_public_url, _normalize_public_website_url, _public_profile_customer_values, _spider_keyword_source_configured, collect_public_website_customer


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
                collected = _package_views.collect_public_website_customer(public_url)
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
