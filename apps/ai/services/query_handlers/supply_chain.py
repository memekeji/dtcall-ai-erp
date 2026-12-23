# -*- coding: utf-8 -*-
"""supply_chain 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class SupplyChainMixin:
    def _extract_supply_chain_entities(self, query_lower, entities, data_type):
        self._extract_time_range_entities(query_lower, entities)
        if any(keyword in query_lower for keyword in ['异常', '有问题', '风险']):
            entities['is_abnormal'] = True

        status_keywords = {
            'forecast': [
                ('reviewing', ['评审中', '待评审']),
                ('approved', ['已通过', '通过的', '已批准']),
                ('rejected', ['已驳回', '已拒绝', '驳回']),
                ('running', ['计算中', '运行中']),
                ('generated', ['已生成', '生成的']),
                ('archived', ['已归档', '归档']),
                ('draft', ['草稿']),
            ],
            'outsource': [
                ('shortage', ['缺料', '欠料']),
                ('ready', ['齐套完成', '已齐套', '齐套']),
                ('checking', ['齐套校验中', '校验中']),
                ('picking', ['备料中', '拣料中']),
                ('issued', ['已发料']),
                ('notified', ['已通知']),
                ('closed', ['已关闭', '关闭']),
                ('draft', ['草稿']),
            ],
            'pr_review': [
                ('manual_review', ['人工复核', '人工审核']),
                ('auto_approved', ['自动通过']),
                ('rule_matched', ['规则命中', '命中规则']),
                ('done', ['已处理', '处理完']),
                ('rejected', ['已拒绝', '已驳回']),
                ('pending', ['待识别', '待审核', '待处理']),
            ],
            'price_review': [
                ('exception', ['异常待处理', '异常']),
                ('reviewing', ['复核中', '审核中']),
                ('parsing', ['解析中']),
                ('breakdown', ['拆解中']),
                ('approved', ['已通过', '通过的']),
                ('draft', ['草稿']),
            ],
            'sample': [
                ('pickup_pending', ['待领样', '待领取']),
                ('picked_up', ['已领样', '已领取']),
                ('received', ['已到货', '到货']),
                ('ordered', ['已下单', '下单']),
                ('closed', ['已关闭', '关闭']),
                ('draft', ['草稿']),
            ],
        }
        for status, keywords in status_keywords.get(data_type, []):
            if any(keyword in query_lower for keyword in keywords):
                entities['status'] = status
                break

    def handle_supply_chain_forecast_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import DemandForecastPlan
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(
                DemandForecastPlan.objects.select_related('product').all(), user),
            entities,
            'supply_chain_forecast',
        )
        return self._build_supply_chain_count(queryset, 'supply_chain_forecast', entities)

    def handle_supply_chain_forecast_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import DemandForecastPlan
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(
                DemandForecastPlan.objects.select_related('product').all(), user),
            entities,
            'supply_chain_forecast',
        )
        return self._build_supply_chain_list(queryset, 'supply_chain_forecast', entities)

    def handle_supply_chain_outsource_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import OutsourceIssueOrder
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(
                OutsourceIssueOrder.objects.select_related('product', 'supplier').all(), user),
            entities,
            'supply_chain_outsource',
        )
        return self._build_supply_chain_count(queryset, 'supply_chain_outsource', entities)

    def handle_supply_chain_outsource_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import OutsourceIssueOrder
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(
                OutsourceIssueOrder.objects.select_related('product', 'supplier').all(), user),
            entities,
            'supply_chain_outsource',
        )
        return self._build_supply_chain_list(queryset, 'supply_chain_outsource', entities)

    def handle_supply_chain_pr_review_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import PRReviewTask
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(PRReviewTask.objects.all(), user),
            entities, 'supply_chain_pr_review')
        return self._build_supply_chain_count(queryset, 'supply_chain_pr_review', entities)

    def handle_supply_chain_pr_review_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import PRReviewTask
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(PRReviewTask.objects.all(), user),
            entities, 'supply_chain_pr_review')
        return self._build_supply_chain_list(queryset, 'supply_chain_pr_review', entities)

    def handle_supply_chain_price_review_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import PriceReviewOrder
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(
                PriceReviewOrder.objects.select_related('inventory_item', 'supplier').all(), user),
            entities,
            'supply_chain_price_review',
        )
        return self._build_supply_chain_count(queryset, 'supply_chain_price_review', entities)

    def handle_supply_chain_price_review_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import PriceReviewOrder
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(
                PriceReviewOrder.objects.select_related('inventory_item', 'supplier').all(), user),
            entities,
            'supply_chain_price_review',
        )
        return self._build_supply_chain_list(queryset, 'supply_chain_price_review', entities)

    def handle_supply_chain_sample_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import SampleRequest
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(
                SampleRequest.objects.select_related('supplier', 'engineer').all(), user),
            entities,
            'supply_chain_sample',
        )
        return self._build_supply_chain_count(queryset, 'supply_chain_sample', entities)

    def handle_supply_chain_sample_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.supply_chain.models import SampleRequest
        queryset = self._apply_supply_chain_filters(
            self._scope_supply_chain_queryset(
                SampleRequest.objects.select_related('supplier', 'engineer').all(), user),
            entities,
            'supply_chain_sample',
        )
        return self._build_supply_chain_list(queryset, 'supply_chain_sample', entities)

    # 生产相关处理函数
