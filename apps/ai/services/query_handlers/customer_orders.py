# -*- coding: utf-8 -*-
"""customer_orders 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class CustomerOrdersMixin:
    def _extract_followup_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['电话跟进', '电话回访', '电话沟通']):
            entities['follow_type'] = 'phone'
        elif any(keyword in query_lower for keyword in ['上门拜访', '拜访跟进', '到访跟进']):
            entities['follow_type'] = 'visit'
        elif '邮件跟进' in query_lower:
            entities['follow_type'] = 'email'
        elif any(keyword in query_lower for keyword in ['会议跟进', '洽谈跟进']):
            entities['follow_type'] = 'meeting'

    def _filter_customer_order_queryset(self, queryset, user, entities=None):
        from apps.customer.models import Customer

        entities = entities or {}
        visible_customer_ids = self._filter_customer_queryset(
            Customer.objects.all(), user, entities
        ).values_list('id', flat=True)
        queryset = queryset.filter(delete_time=0, customer_id__in=visible_customer_ids)

        status = entities.get('status')
        allowed_statuses = {'pending', 'confirmed', 'processing', 'shipped', 'delivered', 'completed', 'cancelled'}
        if status in allowed_statuses:
            queryset = queryset.filter(status=status)

        customer_name = entities.get('customer_name')
        customer_names = entities.get('customer_names') or self._split_named_values(customer_name)
        if customer_names:
            name_filter = models.Q()
            for name in customer_names:
                name_filter |= models.Q(customer__name__icontains=name)
            queryset = queryset.filter(name_filter)

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(
                    order_date__gte=start_at.date(),
                    order_date__lt=end_at.date(),
                )
        return queryset

    def handle_order_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理订单数量查询，支持按客户名称模糊匹配"""
        from apps.customer.models import CustomerOrder

        queryset = self._filter_customer_order_queryset(
            CustomerOrder.objects.all(), user, entities
        )

        count = queryset.count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'order'
        }

    def handle_order_total(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理订单总额查询"""
        from apps.customer.models import CustomerOrder

        queryset = self._filter_customer_order_queryset(
            CustomerOrder.objects.all(), user, entities
        )

        total_amount = queryset.aggregate(
            total=models.Sum('amount'))['total'] or 0
        return {
            'type': 'sum',
            'value': total_amount,
            'data_type': 'order',
            'field': 'amount'
        }

    def handle_order_count_completed(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理已完成订单数量查询"""
        return self.handle_order_count({**entities, 'status': 'completed'}, user)

    def handle_order_count_in_progress(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理进行中订单数量查询"""
        return self.handle_order_count({**entities, 'status': 'processing'}, user)

    def handle_order_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理订单列表查询"""
        from apps.customer.models import CustomerOrder

        queryset = self._filter_customer_order_queryset(
            CustomerOrder.objects.select_related('customer'), user, entities
        )

        customer_id = entities.get('customer_id')
        if customer_id:
            queryset = queryset.filter(customer_id=customer_id)

        # 应用排序
        queryset = queryset.order_by('-order_date')  # 默认按订单日期降序排列

        # 应用分页
        page = entities.get('page', 1)
        page_size = entities.get('page_size', get_default_page_size())
        start_index = (page - 1) * page_size
        end_index = start_index + page_size

        orders = queryset[start_index:end_index]
        order_list = [{
            'id': order.id,
            'customer_name': order.customer.name if order.customer else '',
            'amount': order.amount,
            'status': order.status,
            'order_number': order.order_number,
            'order_date': order.order_date.strftime('%Y-%m-%d %H:%M:%S') if order.order_date else '',
            'delivery_date': getattr(order, 'delivery_date', None).strftime('%Y-%m-%d') if getattr(order, 'delivery_date', None) else '',
            'payment_date': getattr(order, 'payment_date', None).strftime('%Y-%m-%d') if getattr(order, 'payment_date', None) else '',
            'create_time': order.create_time.strftime('%Y-%m-%d %H:%M:%S') if order.create_time else ''
        } for order in orders]

        return {
            'type': 'list',
            'items': order_list,
            'total': queryset.count(),
            'page': page,
            'page_size': page_size,
            'data_type': 'order'
        }

    def handle_order_total_last_month(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理上个月订单总额查询"""
        return self.handle_order_total({**entities, 'time_range': 'last_month'}, user)

    def handle_order_total_this_month(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理本月订单总额查询"""
        return self.handle_order_total({**entities, 'time_range': 'this_month'}, user)

    # 合同相关处理函数
    def handle_contact_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.customer.models import Contact

        queryset = self._filter_contact_queryset(Contact.objects.select_related('customer'), user)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'contact'
        }

    def handle_contact_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.customer.models import Contact

        queryset = self._filter_contact_queryset(
            Contact.objects.select_related('customer').order_by('-is_primary', 'id'),
            user,
        )
        items = [{
            'id': contact.id,
            'name': contact.contact_person,
            'phone': contact.phone,
            'email': contact.email or '',
            'position': contact.position or '',
            'customer_name': contact.customer.name if contact.customer else '',
            'is_primary': contact.is_primary,
        } for contact in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'contact'
        }

    def handle_payment_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import Payment

        queryset = self._apply_datetime_range_filter(
            self._scope_finance_queryset(Payment.objects.all(), user),
            entities,
            'payment_date',
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'payment'
        }

    def handle_payment_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import Expense, Payment

        queryset = self._apply_datetime_range_filter(
            self._scope_finance_queryset(Payment.objects.all(), user),
            entities,
            'payment_date',
        ).order_by('-payment_date')
        payments = list(queryset[self._page_slice(entities)])
        expense_ids = {payment.expense_id for payment in payments if payment.expense_id}
        expense_map = {
            expense.id: expense
            for expense in self._scope_finance_queryset(
                Expense.objects.filter(id__in=expense_ids), user)
        } if expense_ids else {}
        items = []
        for payment in payments:
            expense = expense_map.get(payment.expense_id)
            items.append({
                'id': payment.id,
                'expense_id': payment.expense_id,
                'expense_code': expense.code if expense else '',
                'amount': payment.amount,
                'payment_date': payment.payment_date.strftime('%Y-%m-%d') if payment.payment_date else '',
                'remark': payment.remark or '',
            })
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'payment'
        }

    def handle_followup_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.customer.models import FollowRecord
        queryset = self._filter_followup_queryset(FollowRecord.objects.select_related('customer', 'follow_user'), user)
        queryset = self._apply_followup_filters(queryset, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'followup'
        }

    def handle_followup_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.customer.models import FollowRecord
        queryset = self._filter_followup_queryset(FollowRecord.objects.select_related('customer', 'follow_user'), user)
        queryset = self._apply_followup_filters(queryset, entities)
        followup_list = [{
            'id': followup.id,
            'customer': followup.customer.name if followup.customer else '',
            'follow_type': followup.get_follow_type_display() if hasattr(followup, 'get_follow_type_display') else followup.follow_type,
            'follow_time': followup.follow_time.strftime('%Y-%m-%d %H:%M') if followup.follow_time else '',
            'next_follow_time': followup.next_follow_time.strftime('%Y-%m-%d %H:%M') if followup.next_follow_time else '',
            'creator': getattr(followup.follow_user, 'username', '') if followup.follow_user else ''
        } for followup in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': followup_list,
            'total': queryset.count(),
            'data_type': 'followup'
        }

    def _filter_followup_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset.filter(delete_time=0, customer__delete_time=0)
        user_id = getattr(user, 'id', None)
        return queryset.filter(
            Q(follow_user=user) |
            Q(customer__belong_uid=user_id) |
            build_csv_membership_q('customer__share_ids', user_id)
        ).filter(
            delete_time=0,
            customer__delete_time=0,
        ).distinct()

    def _apply_followup_filters(self, queryset, entities):
        follow_type = entities.get('follow_type')
        if follow_type:
            queryset = queryset.filter(follow_type=follow_type)
        return queryset

    def _filter_contact_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset
        return queryset.filter(
            Q(customer__belong_uid=getattr(user, 'id', None)) |
            build_csv_membership_q('customer__share_ids', getattr(user, 'id', None))
        ).filter(customer__delete_time=0).distinct()

