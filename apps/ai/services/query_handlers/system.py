# -*- coding: utf-8 -*-
"""system 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class SystemMixin:
    def _extract_ai_center_entities(self, query_lower, entities, data_type):
        self._extract_time_range_entities(query_lower, entities)
        if data_type == 'ai_model_config':
            if any(keyword in query_lower for keyword in ['可用', '启用', '激活']):
                entities['is_active'] = True
            elif any(keyword in query_lower for keyword in ['停用', '禁用']):
                entities['is_active'] = False
            if '默认' in query_lower:
                entities['is_default'] = True
            return

        if data_type in {'ai_knowledge_base', 'ai_workflow'}:
            if any(keyword in query_lower for keyword in ['已发布', '发布的']):
                entities['status'] = 'published'
            elif any(keyword in query_lower for keyword in ['草稿']):
                entities['status'] = 'draft'
            elif any(keyword in query_lower for keyword in ['已归档', '归档']):
                entities['status'] = 'archived'
            return

        if data_type == 'ai_task':
            if any(keyword in query_lower for keyword in ['失败', '执行失败']):
                entities['status'] = 'failed'
            elif any(keyword in query_lower for keyword in ['执行中', '运行中']):
                entities['status'] = 'running'
            elif any(keyword in query_lower for keyword in ['已完成', '完成的']):
                entities['status'] = 'completed'
            elif any(keyword in query_lower for keyword in ['待执行', '待处理']):
                entities['status'] = 'pending'

    def handle_ai_model_config_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.ai.models import AIModelConfig
        queryset = self._apply_ai_center_filters(AIModelConfig.objects.all(), entities, 'ai_model_config')
        return self._build_ai_center_count(queryset, 'ai_model_config', entities)

    def handle_ai_model_config_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.ai.models import AIModelConfig
        queryset = self._apply_ai_center_filters(AIModelConfig.objects.all(), entities, 'ai_model_config')
        return self._build_ai_center_list(queryset, 'ai_model_config', entities)

    def handle_ai_knowledge_base_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.ai.services.knowledge_permissions import visible_knowledge_bases
        queryset = self._apply_ai_center_filters(
            visible_knowledge_bases(user, published_only=False),
            entities,
            'ai_knowledge_base',
        )
        return self._build_ai_center_count(queryset, 'ai_knowledge_base', entities)

    def handle_ai_knowledge_base_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.ai.services.knowledge_permissions import visible_knowledge_bases
        queryset = self._apply_ai_center_filters(
            visible_knowledge_bases(user, published_only=False).select_related('creator'),
            entities,
            'ai_knowledge_base',
        )
        return self._build_ai_center_list(queryset, 'ai_knowledge_base', entities)

    def handle_ai_task_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.ai.models import AITask
        queryset = AITask.objects.select_related('user').all()
        if not user.is_superuser:
            queryset = queryset.filter(user=user)
        queryset = self._apply_ai_center_filters(queryset, entities, 'ai_task')
        return self._build_ai_center_count(queryset, 'ai_task', entities)

    def handle_ai_task_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.ai.models import AITask
        queryset = AITask.objects.select_related('user').all()
        if not user.is_superuser:
            queryset = queryset.filter(user=user)
        queryset = self._apply_ai_center_filters(queryset, entities, 'ai_task')
        return self._build_ai_center_list(queryset, 'ai_task', entities)

    def handle_ai_workflow_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.ai.models import AIWorkflow
        queryset = AIWorkflow.objects.select_related('owner').all()
        if not user.is_superuser:
            queryset = queryset.filter(models.Q(owner=user) | models.Q(is_public=True))
        queryset = self._apply_ai_center_filters(queryset, entities, 'ai_workflow')
        return self._build_ai_center_count(queryset, 'ai_workflow', entities)

    def handle_ai_workflow_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.ai.models import AIWorkflow
        queryset = AIWorkflow.objects.select_related('owner').all()
        if not user.is_superuser:
            queryset = queryset.filter(models.Q(owner=user) | models.Q(is_public=True))
        queryset = self._apply_ai_center_filters(queryset, entities, 'ai_workflow')
        return self._build_ai_center_list(queryset, 'ai_workflow', entities)

