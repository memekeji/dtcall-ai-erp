# -*- coding: utf-8 -*-
"""customer 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

"""
通用查询服务
负责处理用户查询，包括意图识别、查询生成、权限检查和结果处理
"""

import logging
import json
import re
from datetime import timedelta
from typing import Dict, Any
from django.db import models
from django.db.models import Q
from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from apps.ai.services.permission_guard import build_csv_membership_q

from apps.ai.services.query_handlers._shared import get_default_page_size, logger


class CustomerMixin:
    def _filter_customer_queryset(self, queryset, user, entities=None):
        entities = entities or {}
        queryset = queryset.filter(delete_time=0)
        if getattr(user, 'is_superuser', False):
            queryset = queryset.filter(belong_uid__gt=0)
        else:
            queryset = queryset.filter(
                models.Q(belong_uid=user.id) |
                build_csv_membership_q('share_ids', user.id)
            )
        if entities.get('scope') == 'owned_by_me':
            queryset = queryset.filter(belong_uid=user.id)
        days_back = entities.get('days_back')
        if days_back:
            queryset = queryset.filter(
                create_time__gte=timezone.now() - timedelta(days=int(days_back))
            )
        return queryset.distinct()

    def _filter_deal_customer_queryset(self, user, entities=None):
        from apps.customer.models import Customer, CustomerOrder

        entities = entities or {}
        visible_customers = self._filter_customer_queryset(
            Customer.objects.all(), user, entities
        )
        order_queryset = self._filter_customer_order_queryset(
            CustomerOrder.objects.all(), user, entities
        )
        customer_ids = order_queryset.values_list('customer_id', flat=True).distinct()
        return visible_customers.filter(id__in=customer_ids).distinct()

    def _filter_potential_customer_queryset(self, user, entities=None):
        from apps.customer.models import Customer, CustomerOrder

        entities = entities or {}
        visible_customers = self._filter_customer_queryset(
            Customer.objects.all(), user, entities
        )
        customer_ids_with_orders = self._filter_customer_order_queryset(
            CustomerOrder.objects.all(), user, {}
        ).values_list('customer_id', flat=True).distinct()
        return visible_customers.exclude(
            id__in=customer_ids_with_orders
        ).filter(intent_status__gt=0)

    def handle_greeting(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理问候语"""
        return {
            'type': 'greeting',
            'value': '你好！我是您的智能助手，很高兴为您服务。请问有什么可以帮助您的吗？',
            'data_type': 'general'
        }

    def handle_ai_chat(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理AI聊天意图"""
        return {
            'type': 'ai_chat',
            'value': '您好！我是您的智能助手，我可以帮助您查询数据、管理客户、处理订单等。请问有什么可以帮助您的吗？',
            'data_type': 'general'
        }

    def handle_customer_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理客户数量查询"""
        from apps.customer.models import Customer

        queryset = self._filter_customer_queryset(Customer.objects.all(), user, entities)
        status = entities.get('status')
        if isinstance(status, int):
            queryset = queryset.filter(intent_status=status)

        count = queryset.count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'customer'
        }

    def handle_customer_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理客户列表查询"""
        from apps.customer.models import Customer

        queryset = self._filter_customer_queryset(
            Customer.objects.all(), user, entities
        ).annotate(
            order_count=models.Count(
                'orders',
                filter=models.Q(
                    orders__delete_time=0)),
            contract_count=models.Count(
                'contracts',
                filter=models.Q(
                    contracts__delete_time=0)),
            project_count=models.Count('projects'),
            invoice_count=models.Count(
                'invoices',
                filter=models.Q(
                    invoices__delete_time=0)))
        status = entities.get('status')
        if isinstance(status, int):
            queryset = queryset.filter(intent_status=status)

        # 应用排序
        queryset = queryset.order_by('-create_time')  # 默认按创建时间降序排列

        # 应用分页
        page = entities.get('page', 1)
        page_size = entities.get('page_size', get_default_page_size())
        start_index = (page - 1) * page_size
        end_index = start_index + page_size

        customers = queryset[start_index:end_index]
        customer_list = [{
            'id': customer.id,
            'name': customer.name,
            'source': customer.customer_source.title if customer.customer_source else '',  # 使用title属性
            'status': customer.intent_status,  # 使用intent_status字段代替customer_status
            'phone': '',  # Customer模型中没有phone字段
            'email': '',  # Customer模型中没有email字段
            'address': customer.address,
            'create_time': customer.create_time.strftime('%Y-%m-%d %H:%M:%S') if customer.create_time else '',
            # 使用principal字段获取负责人名称
            'belong_to': customer.principal.name if customer.principal else '未分配'
        } for customer in customers]

        return {
            'type': 'list',
            'items': customer_list,
            'total': queryset.count(),
            'page': page,
            'page_size': page_size,
            'data_type': 'customer'
        }

    def handle_customer_deal_last_month(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理上个月成交客户查询"""
        return self._build_deal_customer_list(
            {**entities, 'status': 'deal', 'time_range': 'last_month'}, user
        )

    def customer_deal_ranking(self, user, filters):
        from decimal import Decimal
        from apps.customer.models import CustomerOrder

        orders = self._filter_customer_order_queryset(CustomerOrder.objects.all(), user, filters)
        grouped = orders.values('customer_id', 'customer__name').annotate(
            amount=models.Sum('amount'), order_count=models.Count('pk')).order_by('-amount', 'customer_id')
        total = grouped.count()
        total_amount = orders.aggregate(amount=models.Sum('amount'))['amount'] or Decimal('0')
        page = filters.get('page', 1)
        page_size = filters.get('page_size', 20)
        rows = [{'rank': (page - 1) * page_size + index + 1, 'customer_id': row['customer_id'],
                 'name': row['customer__name'], 'amount': row['amount'], 'order_count': row['order_count']}
                for index, row in enumerate(grouped[(page - 1) * page_size:page * page_size])]
        maximum = grouped.first()
        message = f'按系统现有成交口径（存在未删除订单），共有 {total} 个成交客户，订单金额合计 ¥{total_amount:,.2f}。'
        if maximum:
            message += f" 金额最大的是 {maximum['customer__name']}，累计 ¥{maximum['amount']:,.2f}（并列时按客户ID排序）。"
        message += ' 金额为订单金额，不代表已收款；包含所有履约状态。'
        if total > len(rows):
            message += f' 当前为第 {page} 页，每页 {page_size} 条。'
        return {'success': True, 'data': {'items': rows, 'total': total, 'total_amount': total_amount,
                'page': page, 'page_size': page_size}, 'message': message, 'authoritative_answer': True,
                'components': [{'type': 'table', 'title': '成交客户金额排名', 'columns': [
                    {'key': 'rank', 'label': '排名'}, {'key': 'name', 'label': '客户'},
                    {'key': 'amount', 'label': '订单金额'}, {'key': 'order_count', 'label': '订单数'}],
                    'rows': [{**row, 'amount': f"¥{row['amount']:,.2f}"} for row in rows]}]}

    def handle_customer_count_deal(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理成交客户数量查询"""
        queryset = self._filter_deal_customer_queryset(user, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'customer',
            'status': 'deal',
            'time_range': entities.get('time_range'),
        }

    def handle_customer_count_potential(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理潜在客户数量查询"""
        queryset = self._filter_potential_customer_queryset(user, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'customer',
            'status': 'potential'
        }

    def handle_customer_list_deal(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理成交客户列表查询"""
        return self._build_deal_customer_list({**entities, 'status': 'deal'}, user)

    def handle_customer_list_potential(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理潜在客户列表查询"""
        queryset = self._filter_potential_customer_queryset(user, entities).select_related(
            'customer_source'
        ).order_by('-create_time')
        customers = queryset[self._page_slice(entities)]
        customer_list = [{
            'id': customer.id,
            'name': customer.name,
            'source': customer.customer_source.title if customer.customer_source else '',
            'status': customer.intent_status
        } for customer in customers]
        return {
            'type': 'list',
            'items': customer_list,
            'total': queryset.count(),
            'data_type': 'customer',
            'status': 'potential'}

    def handle_customer_deal_this_month(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理本月成交客户查询"""
        return self._build_deal_customer_list(
            {**entities, 'status': 'deal', 'time_range': 'this_month'}, user
        )

    def _build_deal_customer_list(self, entities, user):
        queryset = self._filter_deal_customer_queryset(user, entities).select_related(
            'customer_source', 'principal'
        ).order_by('-create_time')
        page = entities.get('page', 1)
        page_size = entities.get('page_size', get_default_page_size())
        start_index = (page - 1) * page_size
        customers = queryset[start_index:start_index + page_size]
        return {
            'type': 'list',
            'items': [{
                'id': customer.id,
                'name': customer.name,
                'source': customer.customer_source.title if customer.customer_source else '',
                'status': customer.intent_status,
                'belong_user': customer.principal.name if customer.principal else '',
            } for customer in customers],
            'total': queryset.count(),
            'page': page,
            'page_size': page_size,
            'data_type': 'customer',
            'time_range': entities.get('time_range'),
            'event': 'deal',
            'status': 'deal',
        }

    def handle_customer_detail(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理客户详情查询，包括关联的订单、合同、发票等"""
        from apps.customer.crm.permissions import customer_scope
        from apps.customer.models import Customer, CustomerOrder, CustomerInvoice
        from apps.contract.models import Contract
        from django.db import models

        # 获取客户名称
        customer_name = entities.get('customer_name')
        if not customer_name:
            return {
                'type': 'error',
                'message': '请提供客户名称',
                'data_type': 'customer'
            }

        # 构建查询集，考虑用户权限
        customer_queryset = customer_scope(user)

        # 查找客户
        customer = customer_queryset.filter(
            name__icontains=customer_name).first()
        if not customer:
            return {
                'type': 'error',
                'message': f'未找到名称包含{customer_name}的客户',
                'data_type': 'customer'
            }

        primary_contact = customer.contacts.filter(is_primary=True).first()

        # 获取客户的所有订单
        orders = CustomerOrder.objects.filter(
            customer=customer, delete_time=0).order_by('-order_date', '-pk')
        order_list = [{
            'order_id': order.id,
            'order_number': order.order_number,
            'amount': order.amount,
            'status': order.status,
            'order_date': order.order_date.strftime('%Y-%m-%d %H:%M:%S') if order.order_date else '',
            'delivery_date': (
                getattr(order, 'delivery_date', None).strftime('%Y-%m-%d')
                if getattr(order, 'delivery_date', None) else '')
        } for order in orders]

        contract_link = models.Q(customer_id=customer.pk)
        if customer.name and not Customer.objects.filter(
                name=customer.name).exclude(pk=customer.pk).exists():
            contract_link |= models.Q(customer_id=0, customer=customer.name)
        contracts = self._filter_contract_queryset(
            Contract.objects.filter(contract_link), user).order_by('-sign_time', '-pk')
        import time
        contract_list = [
            {
                'contract_id': contract.id,
                'contract_no': contract.code,
                'amount': contract.cost,
                'status': contract.check_status,
                'sign_date': time.strftime(
                    '%Y-%m-%d',
                    time.localtime(
                        contract.sign_time)) if contract.sign_time else ''} for contract in contracts]

        # 获取客户的所有发票
        invoices = CustomerInvoice.objects.filter(
            customer=customer, delete_time=0).order_by('-invoice_date', '-pk')
        invoice_list = [{
            'invoice_id': invoice.id,
            'invoice_no': invoice.invoice_number,
            'amount': invoice.amount,
            'status': invoice.status,
            'issue_date': invoice.invoice_date.strftime('%Y-%m-%d') if invoice.invoice_date else ''
        } for invoice in invoices]

        # 计算统计数据
        total_orders = orders.count()
        total_order_amount = orders.aggregate(
            total=models.Sum('amount'))['total'] or 0
        total_contracts = contracts.count()
        total_invoices = invoices.count()

        # 构建响应
        return {
            'type': 'detail',
            'customer': {
                'id': customer.id,
                'name': customer.name,
                'phone': primary_contact.phone if primary_contact else '',
                'email': primary_contact.email if primary_contact else '',
                'address': customer.address,
                'source': customer.customer_source.title if customer.customer_source else '',
                'status': customer.intent_status,
                'create_time': customer.create_time.strftime('%Y-%m-%d %H:%M:%S') if customer.create_time else ''
            },
            'orders': order_list,
            'contracts': contract_list,
            'invoices': invoice_list,
            'statistics': {
                'total_orders': total_orders,
                'total_order_amount': total_order_amount,
                'total_contracts': total_contracts,
                'total_invoices': total_invoices
            },
            'data_type': 'customer'
        }

    # 订单相关处理函数
