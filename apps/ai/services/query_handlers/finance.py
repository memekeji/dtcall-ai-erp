# -*- coding: utf-8 -*-
"""finance 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class FinanceMixin:
    def _extract_finance_expense_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['审核通过', '审批通过', '已通过']):
            entities['check_status'] = 'approved'
        elif any(keyword in query_lower for keyword in ['审核中', '审批中']):
            entities['check_status'] = 'reviewing'
        elif any(keyword in query_lower for keyword in ['待审核', '待审批']):
            entities['check_status'] = 'pending'
        elif any(keyword in query_lower for keyword in ['审核不通过', '审批不通过', '已驳回', '驳回']):
            entities['check_status'] = 'rejected'
        elif any(keyword in query_lower for keyword in ['撤销审核', '已撤销']):
            entities['check_status'] = 'cancelled'

    def _extract_finance_invoice_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['部分回款', '部分到账']):
            entities['enter_status'] = 'partial'
        elif any(keyword in query_lower for keyword in ['全部回款', '全额回款', '已回款']):
            entities['enter_status'] = 'full'
        elif any(keyword in query_lower for keyword in ['未回款', '未到账']):
            entities['enter_status'] = 'none'
        if any(keyword in query_lower for keyword in ['审核通过', '审批通过', '已通过']):
            entities['check_status'] = 'approved'
        elif any(keyword in query_lower for keyword in ['审核中', '审批中']):
            entities['check_status'] = 'reviewing'
        elif any(keyword in query_lower for keyword in ['待审核', '待审批']):
            entities['check_status'] = 'pending'

    def _extract_advanced_finance_entities(self, query_lower, entities):
        self._extract_time_range_entities(query_lower, entities)
        if any(keyword in query_lower for keyword in ['未匹配', '未对上']):
            entities['match_status'] = 'unmatched'
        elif any(keyword in query_lower for keyword in ['已匹配', '已对上']):
            entities['match_status'] = 'matched'

        if any(keyword in query_lower for keyword in ['收入流水', '收入方向', '收款流水', '入账']):
            entities['direction'] = 'in'
        elif any(keyword in query_lower for keyword in ['支出流水', '支出方向', '付款流水', '出账']):
            entities['direction'] = 'out'

        if any(keyword in query_lower for keyword in ['停用', '禁用']):
            entities['status'] = 'inactive'
        elif any(keyword in query_lower for keyword in ['启用', '可用', '正常']):
            entities['status'] = 'active'
        elif any(keyword in query_lower for keyword in ['草稿']):
            entities['status'] = 'draft'
        elif any(keyword in query_lower for keyword in ['执行中', '生效中']):
            entities['status'] = 'active'
        elif any(keyword in query_lower for keyword in ['已关闭', '关闭']):
            entities['status'] = 'closed'
        elif any(keyword in query_lower for keyword in ['逾期', '已逾期']):
            entities['status'] = 'overdue'
        elif any(keyword in query_lower for keyword in ['坏账']):
            entities['status'] = 'bad_debt'
        elif any(keyword in query_lower for keyword in ['部分收款', '部分付款']):
            entities['status'] = 'partial'
        elif any(keyword in query_lower for keyword in ['已结清', '结清']):
            entities['status'] = 'settled'
        elif any(keyword in query_lower for keyword in ['待收款', '待收']):
            entities['status'] = 'pending'
        elif any(keyword in query_lower for keyword in ['待付款', '待付']):
            entities['status'] = 'pending'

    def _filter_customer_invoice_queryset(self, queryset, user, entities=None):
        from apps.customer.models import Customer

        entities = entities or {}
        visible_customer_ids = self._filter_customer_queryset(
            Customer.objects.all(), user, entities
        ).values_list('id', flat=True)
        queryset = queryset.filter(delete_time=0, customer_id__in=visible_customer_ids)

        status = entities.get('status')
        allowed_statuses = {'draft', 'issued', 'sent', 'received', 'paid', 'cancelled'}
        if status in allowed_statuses:
            queryset = queryset.filter(status=status)

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(
                    invoice_date__gte=start_at.date(),
                    invoice_date__lt=end_at.date(),
                )
        return queryset

    def handle_invoice_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理发票数量查询"""
        from apps.customer.models import CustomerInvoice
        queryset = self._filter_customer_invoice_queryset(
            CustomerInvoice.objects.all(), user, entities
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'invoice'
        }

    def handle_invoice_count_issued(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理已开具发票数量查询"""
        return self.handle_invoice_count({**entities, 'status': 'issued'}, user)

    def handle_invoice_count_unissued(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理未开具发票数量查询"""
        return self.handle_invoice_count({**entities, 'status': 'draft'}, user)

    def handle_invoice_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理发票列表查询"""
        from apps.customer.models import CustomerInvoice

        queryset = self._filter_customer_invoice_queryset(
            CustomerInvoice.objects.select_related('customer'), user, entities
        )

        customer_id = entities.get('customer_id')
        if customer_id:
            queryset = queryset.filter(customer_id=customer_id)

        invoice_number = entities.get('invoice_number') or entities.get('invoice_no')
        if invoice_number:
            queryset = queryset.filter(invoice_number__icontains=invoice_number)

        # 应用排序
        queryset = queryset.order_by('-invoice_date')

        # 应用分页
        page = entities.get('page', 1)
        page_size = entities.get('page_size', get_default_page_size())
        start_index = (page - 1) * page_size
        end_index = start_index + page_size

        invoices = queryset[start_index:end_index]
        invoice_list = [{
            'id': invoice.id,
            'customer_name': invoice.customer.name if invoice.customer else '',
            'invoice_no': invoice.invoice_number,
            'amount': invoice.amount,
            'status': invoice.status,
            'issue_date': invoice.invoice_date.strftime('%Y-%m-%d') if invoice.invoice_date else '',
            'due_date': '',
            'create_time': invoice.create_time.strftime('%Y-%m-%d %H:%M:%S') if invoice.create_time else ''
        } for invoice in invoices]

        return {
            'type': 'list',
            'items': invoice_list,
            'total': queryset.count(),
            'page': page,
            'page_size': page_size,
            'data_type': 'invoice'
        }

    # 员工相关处理函数
    def handle_finance_expense_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理报销数量查询"""
        from apps.finance.models import Expense
        queryset = self._apply_finance_expense_filters(
            self._scope_finance_queryset(Expense.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'finance_expense',
            'status': entities.get('status'),
        }

    def handle_finance_expense_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理报销列表查询"""
        from apps.finance.models import Expense
        queryset = self._apply_finance_expense_filters(
            self._scope_finance_queryset(Expense.objects.all(), user), entities)
        expenses = queryset[self._page_slice(entities)]
        expense_list = [{
            'id': expense.id,
            'code': expense.code,
            'cost': expense.cost,
            'pay_status': '已打款' if expense.pay_status == 1 else '待打款',
            'check_status': expense.check_status
        } for expense in expenses]
        return {
            'type': 'list',
            'items': expense_list,
            'total': queryset.count(),
            'data_type': 'finance_expense',
            'status': entities.get('status'),
        }

    def handle_finance_expense_total(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import Expense

        queryset = self._apply_finance_expense_filters(
            self._scope_finance_queryset(Expense.objects.all(), user), entities)
        total_cost = queryset.aggregate(total=models.Sum('cost'))['total'] or 0
        return {
            'type': 'sum',
            'value': total_cost,
            'data_type': 'finance_expense',
            'field': 'cost',
            'time_range': entities.get('time_range'),
        }

    def handle_finance_invoice_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理发票数量查询"""
        from apps.finance.models import Invoice
        queryset = self._apply_finance_invoice_filters(
            self._scope_finance_queryset(Invoice.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'finance_invoice',
            'status': entities.get('status'),
        }

    def handle_finance_invoice_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理发票列表查询"""
        from apps.finance.models import Invoice
        queryset = self._apply_finance_invoice_filters(
            self._scope_finance_queryset(Invoice.objects.all(), user), entities)
        invoices = queryset[self._page_slice(entities)]
        invoice_list = [{
            'id': invoice.id,
            'code': invoice.code,
            'amount': invoice.amount,
            'open_status': '已开票' if invoice.open_status == 1 else '未开票',
            'invoice_type': invoice.invoice_type
        } for invoice in invoices]
        return {
            'type': 'list',
            'items': invoice_list,
            'total': queryset.count(),
            'data_type': 'finance_invoice',
            'status': entities.get('status'),
        }

    def handle_finance_income_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理回款数量查询"""
        from apps.finance.models import Income
        queryset = self._apply_datetime_range_filter(
            self._scope_finance_queryset(Income.objects.all(), user), entities, 'income_date')
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'finance_income'
        }

    def handle_finance_income_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理回款列表查询"""
        from apps.finance.models import Income
        scoped_income = self._scope_finance_queryset(Income.objects.all(), user)
        incomes = self._apply_datetime_range_filter(
            scoped_income, entities, 'income_date')[self._page_slice(entities)]
        income_list = [{
            'id': income.id,
            'invoice_code': getattr(getattr(income, 'invoice', None), 'code', ''),
            'amount': income.amount,
            'income_date': income.income_date.strftime('%Y-%m-%d')
        } for income in incomes]
        return {
            'type': 'list',
            'items': income_list,
            'total': self._apply_datetime_range_filter(
                scoped_income, entities, 'income_date').count(),
            'data_type': 'finance_income'
        }

    def handle_finance_order_record_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理订单财务记录数量查询"""
        from apps.finance.models import OrderFinanceRecord
        count = self._filter_finance_order_record_queryset(
            self._scope_finance_queryset(OrderFinanceRecord.objects.all(), user), entities).count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'finance_order_record'
        }

    def handle_finance_order_record_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理订单财务记录列表查询"""
        from apps.finance.models import OrderFinanceRecord
        queryset = self._filter_finance_order_record_queryset(
            self._scope_finance_queryset(OrderFinanceRecord.objects.all(), user), entities)
        records = queryset[self._page_slice(entities)]
        record_list = [{
            'id': record.id,
            'order_number': getattr(getattr(record, 'order', None), 'order_number', '') or f'订单{record.order_id}',
            'total_amount': record.total_amount,
            'paid_amount': record.paid_amount,
            'payment_status': record.payment_status
        } for record in records]
        return {
            'type': 'list',
            'items': record_list,
            'total': queryset.count(),
            'data_type': 'finance_order_record'
        }

    def handle_finance_account_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import FinanceAccount
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(FinanceAccount.objects.all(), user),
            entities, 'finance_account')
        return self._build_advanced_finance_count(queryset, 'finance_account', entities)

    def handle_finance_account_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import FinanceAccount
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(FinanceAccount.objects.all(), user),
            entities, 'finance_account')
        return self._build_advanced_finance_list(queryset, 'finance_account', entities)

    def handle_finance_budget_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import FinanceBudget
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(FinanceBudget.objects.all(), user),
            entities, 'finance_budget')
        return self._build_advanced_finance_count(queryset, 'finance_budget', entities)

    def handle_finance_budget_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import FinanceBudget
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(FinanceBudget.objects.all(), user),
            entities, 'finance_budget')
        return self._build_advanced_finance_list(queryset, 'finance_budget', entities)

    def handle_finance_receivable_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import AccountsReceivable
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(AccountsReceivable.objects.all(), user),
            entities, 'finance_receivable')
        return self._build_advanced_finance_count(queryset, 'finance_receivable', entities)

    def handle_finance_receivable_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import AccountsReceivable
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(AccountsReceivable.objects.all(), user),
            entities, 'finance_receivable')
        return self._build_advanced_finance_list(queryset, 'finance_receivable', entities)

    def handle_finance_payable_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import AccountsPayable
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(AccountsPayable.objects.all(), user),
            entities, 'finance_payable')
        return self._build_advanced_finance_count(queryset, 'finance_payable', entities)

    def handle_finance_payable_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import AccountsPayable
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(AccountsPayable.objects.all(), user),
            entities, 'finance_payable')
        return self._build_advanced_finance_list(queryset, 'finance_payable', entities)

    def handle_finance_bank_transaction_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import BankTransaction
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(
                BankTransaction.objects.select_related('account').all(), user),
            entities,
            'finance_bank_transaction',
        )
        return self._build_advanced_finance_count(queryset, 'finance_bank_transaction', entities)

    def handle_finance_bank_transaction_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.finance.models import BankTransaction
        queryset = self._apply_advanced_finance_filters(
            self._scope_finance_queryset(
                BankTransaction.objects.select_related('account').all(), user),
            entities,
            'finance_bank_transaction',
        )
        return self._build_advanced_finance_list(queryset, 'finance_bank_transaction', entities)

    def _filter_finance_order_record_queryset(self, queryset, entities: Dict[str, Any]):
        status = (entities or {}).get('status')
        if status in {'pending', 'partial', 'paid', 'overdue'}:
            queryset = queryset.filter(payment_status=status)
        return queryset

