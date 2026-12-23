# -*- coding: utf-8 -*-
"""contract 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class ContractMixin:
    def _extract_contract_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['审核中', '审批中']):
            entities['status'] = 'reviewing'
        elif any(keyword in query_lower for keyword in ['待审核', '待审批']):
            entities['status'] = 'pending'
        elif any(keyword in query_lower for keyword in ['审核通过', '审批通过', '已生效']):
            entities['status'] = 'effective'
        elif any(keyword in query_lower for keyword in ['审核不通过', '审批不通过', '已驳回']):
            entities['status'] = 'rejected'
        elif '已过期' in query_lower:
            entities['status'] = 'expired'

    def _filter_contract_queryset(self, queryset, user, entities=None):
        entities = entities or {}
        queryset = queryset.filter(
            delete_time=0,
            archive_time=0,
            stop_time=0,
            void_time=0,
        )
        if not getattr(user, 'is_superuser', False) and not user.has_perm('contract.admin'):
            queryset = queryset.filter(
                models.Q(admin_id=user.id) |
                build_csv_membership_q('check_uids', user.id)
            )
        return self._apply_contract_filters(queryset, entities)

    def _apply_contract_filters(self, queryset, entities):
        status = entities.get('status')
        status_mapping = {
            'pending': 0,
            'reviewing': 1,
            'effective': 2,
            'approved': 2,
            'rejected': 3,
            'cancelled': 4,
        }
        if status == 'expired':
            import time
            queryset = queryset.filter(end_time__lt=int(time.time()), delete_time=0)
        elif status in status_mapping:
            queryset = queryset.filter(check_status=status_mapping[status])
        elif isinstance(status, int):
            queryset = queryset.filter(check_status=status)
        return queryset.filter(delete_time=0)

    def handle_contract_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理合同数量查询"""
        from apps.contract.models import Contract
        queryset = self._filter_contract_queryset(Contract.objects.all(), user, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'contract'
        }

    def handle_contract_count_effective(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理已生效合同数量查询"""
        from apps.contract.models import Contract
        # 已生效合同应该是指审核通过且未过期的合同
        import time
        current_time = int(time.time())
        queryset = self._filter_contract_queryset(Contract.objects.all(), user)
        count = queryset.filter(
            check_status=2,  # 审核通过
            end_time__gt=current_time,  # 未过期
        ).count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'contract',
            'status': '已生效'
        }

    def handle_contract_count_expired(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理已过期合同数量查询"""
        from apps.contract.models import Contract
        import time
        current_time = int(time.time())
        queryset = self._filter_contract_queryset(Contract.objects.all(), user)
        count = queryset.filter(end_time__lt=current_time).count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'contract',
            'status': '已过期'
        }

    def handle_contract_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理合同列表查询"""
        from apps.contract.models import Contract
        import time

        queryset = self._filter_contract_queryset(Contract.objects.all(), user, entities)

        customer = entities.get('customer')
        if customer:
            queryset = queryset.filter(customer__icontains=customer)

        # 应用排序
        queryset = queryset.order_by('-sign_time')  # 默认按签约时间降序排列

        # 应用分页
        page = entities.get('page', 1)
        page_size = entities.get('page_size', get_default_page_size())
        start_index = (page - 1) * page_size
        end_index = start_index + page_size

        contracts = queryset[start_index:end_index]
        contract_list = [{
            'id': contract.id,
            'customer_name': contract.customer,  # customer是CharField，直接存储客户名称
            'contract_no': contract.code,
            'amount': contract.cost,  # 金额字段是cost
            'status': contract.check_status,  # 状态字段是check_status
            'sign_date': time.strftime('%Y-%m-%d', time.localtime(contract.sign_time)) if contract.sign_time else '',
            'start_time': time.strftime('%Y-%m-%d', time.localtime(contract.start_time)) if contract.start_time else '',
            'end_time': time.strftime('%Y-%m-%d', time.localtime(contract.end_time)) if contract.end_time else '',
            'create_time': self._format_timestamp_or_datetime(contract.create_time, '%Y-%m-%d %H:%M:%S') if contract.create_time else ''
        } for contract in contracts]

        return {
            'type': 'list',
            'items': contract_list,
            'total': queryset.count(),
            'page': page,
            'page_size': page_size,
            'data_type': 'contract'
        }

    def handle_contract_total(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理合同总额查询"""
        from apps.contract.models import Contract
        queryset = self._filter_contract_queryset(Contract.objects.all(), user, entities)
        total_amount = queryset.aggregate(
            total=models.Sum('cost'))['total'] or 0
        return {
            'type': 'sum',
            'value': total_amount,
            'data_type': 'contract',
            'field': 'cost'
        }

    # 项目相关处理函数
