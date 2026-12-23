# -*- coding: utf-8 -*-
"""execution 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class ExecutionMixin:
    def process_query(
            self,
            user: User,
            query: str,
            intent_result: Dict[str, Any] | None = None,
            context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        处理用户查询

        Args:
            user: 当前用户
            query: 用户查询文本
            intent_result: AI 意图识别结果

        Returns:
            Dict[str, Any]: 查询结果
        """
        try:
            intent_result = intent_result or {}
            specific_intent, specific_entities = self.resolve_specific_intent(query, intent_result, context=context)
            if specific_entities.get('unsupported'):
                return {'success': False, 'requires_confirmation': False, 'message': specific_entities['unsupported']}
            write_intent = specific_entities.pop('write_intent', None)
            if write_intent:
                return self._build_write_confirmation_result(user, query, write_intent)

            if not self.check_permission(user, 'data_query'):
                return {
                    'success': False,
                    'message': '您没有权限访问该数据',
                    'suggestion': '请联系管理员获取相应权限'
                }

            if (
                    specific_intent and
                    specific_intent != 'composite_query' and
                    not self.check_permission(user, specific_intent)):
                return {
                    'success': False,
                    'message': '您没有权限访问该数据',
                    'suggestion': '请联系管理员获取相应权限'
                }

            composite_query = specific_entities.get('composite_query') or {}
            if specific_intent == 'composite_query':
                for resource in composite_query.get('resources') or []:
                    if not self.check_permission(user, resource):
                        resource_name = self._get_resource_display_name(resource)
                        return {
                            'success': False,
                            'message': f'您没有权限访问{resource_name}数据',
                            'suggestion': '请联系管理员获取相应权限'
                        }

            result = None

            if specific_intent:
                result = self.execute_query(
                    specific_intent, specific_entities, user)
            else:
                result = self.execute_query('ai_chat', {}, user)

            formatted_result = self.format_result(result)
            components = self.build_result_components(result)
            display_summary = self.build_result_display_summary(result)

            return {
                'success': True,
                'intent': 'data_query',
                'specific_intent': specific_intent,
                'confidence': intent_result.get('confidence', 1.0),
                'result': formatted_result,
                'entities': specific_entities,
                'data': result,
                'components': components,
                'display_summary': display_summary,
            }

        except Exception as e:
            logger.error(f"处理查询失败: {str(e)}")
            return {
                'success': False,
                'message': '查询过程中发生错误，请稍后重试'
            }

    def execute_query(self,
                      intent: str,
                      entities: Dict[str,
                                     Any],
                      user: User) -> Any:
        """执行查询

        Args:
            intent: 查询意图
            entities: 实体
            user: 当前用户

        Returns:
            Any: 查询结果
        """
        # 获取处理函数
        handler = self.intent_handlers.get(intent)
        if not handler:
            raise NotImplementedError(f"未实现的意图: {intent}")

        result = handler(entities, user)
        if isinstance(result, dict) and result.get('type') == 'list':
            page = max(int(entities.get('page') or 1), 1)
            page_size = min(max(int(entities.get('page_size') or result.get('page_size') or 5), 1), 100)
            result.update(page=page, page_size=page_size,
                          next_page=page + 1 if page * page_size < result.get('total', 0) else None)
        return result

