# -*- coding: utf-8 -*-
"""results 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class ResultsMixin:
    def build_result_components(self, result: Dict[str, Any] | None) -> list[Dict[str, Any]]:
        if not isinstance(result, dict):
            return []
        result_type = result.get('type')
        if result_type == 'composite':
            if result.get('mode') == 'related':
                components = self._build_related_result_components(result)
            else:
                components = self._build_parallel_result_components(result)
        elif result_type == 'list':
            table = self._build_table_component(
                result.get('items') or [],
                title=f"{self._get_resource_display_name(result.get('data_type'))}明细",
            )
            components = [table] if table else [{
                'type': 'empty_state',
                'title': '暂无匹配数据',
                'message': '当前筛选条件下没有可显示的记录。',
            }]
        elif result_type in {'count', 'sum'}:
            components = [{
                'type': 'metric',
                'title': self._get_resource_display_name(result.get('data_type')),
                'label': '数量' if result_type == 'count' else self._field_display_name(result.get('field')),
                'value': result.get('value', 0),
                'format': 'number' if result_type == 'count' else self._field_format(result.get('field')),
            }]
        else:
            components = []
        return json.loads(json.dumps(components, cls=DjangoJSONEncoder))

    def build_result_display_summary(self, result: Dict[str, Any] | None) -> str:
        if not isinstance(result, dict):
            return '查询已完成，详细结果见下方。'
        result_type = result.get('type')
        if result_type == 'composite':
            if result.get('mode') == 'related':
                resource_name = self._get_resource_display_name(result.get('root_resource'))
                return f"查询完成，共匹配 {result.get('total', 0)} 个{resource_name}，明细和对比见下方。"
            return '多项查询已完成，各模块结果和指标对比见下方。'
        if result_type == 'list':
            resource_name = self._get_resource_display_name(result.get('data_type'))
            return f"查询完成，共匹配 {result.get('total', 0)} 条{resource_name}数据，明细见下方。"
        if result_type in {'count', 'sum'}:
            return '查询完成，核心指标如下。'
        return '查询已完成，详细结果见下方。'

    def _build_related_result_components(self, result: Dict[str, Any]) -> list[Dict[str, Any]]:
        rows = []
        root_resource = result.get('root_resource')
        metric_keys = []
        for item in result.get('items') or []:
            root = dict(item.get('root') or {})
            row = {
                key: value for key, value in root.items()
                if key != 'id'
            }
            for resource, relation in (item.get('relations') or {}).items():
                count_key = f'{resource}_count'
                row[count_key] = relation.get('total', 0)
                if count_key not in metric_keys:
                    metric_keys.append(count_key)
                for field, value in (relation.get('aggregates') or {}).items():
                    metric_key = f'{resource}_{field}'
                    row[metric_key] = value
                    if metric_key not in metric_keys:
                        metric_keys.insert(0, metric_key)
            rows.append(row)

        columns = self._infer_component_columns(rows)
        components = []
        if columns:
            column_keys = [column['key'] for column in columns]
            components.append({
                'type': 'table',
                'title': f'{self._get_resource_display_name(root_resource)}组合查询',
                'columns': columns,
                'rows': [
                    {key: row.get(key) for key in column_keys}
                    for row in rows[:50]
                ],
            })

        chart_key = next((key for key in metric_keys if any(
            suffix in key for suffix in ('_amount', '_cost', '_hours', '_quantity', '_budget')
        )), None)
        if not chart_key:
            chart_key = next((key for key in metric_keys if key.endswith('_count')), None)
        label_key = next((key for key in ('name', 'title', 'code') if any(
            row.get(key) not in (None, '') for row in rows
        )), None)
        if chart_key and label_key and len(rows) > 1:
            chart_rows = rows[:8]
            components.append({
                'type': 'chart',
                'chart_type': 'bar',
                'title': self._component_column_label(chart_key),
                'labels': [row.get(label_key, '') for row in chart_rows],
                'datasets': [{
                    'key': chart_key,
                    'label': self._component_column_label(chart_key),
                    'data': [row.get(chart_key, 0) or 0 for row in chart_rows],
                }],
            })
        if not components:
            components.append({
                'type': 'empty_state',
                'title': '暂无匹配数据',
                'message': '当前组合条件下没有可显示的记录。',
            })
        return components

    def _build_parallel_result_components(self, result: Dict[str, Any]) -> list[Dict[str, Any]]:
        components = []
        metrics = []
        for resource, section in (result.get('sections') or {}).items():
            section_type = section.get('type')
            if section_type in {'count', 'sum'}:
                metrics.append({
                    'key': resource,
                    'label': self._get_resource_display_name(resource),
                    'value': section.get('value', 0),
                    'format': 'number' if section_type == 'count' else self._field_format(section.get('field')),
                })
            elif section_type == 'list':
                table = self._build_table_component(
                    section.get('items') or [],
                    title=f'{self._get_resource_display_name(resource)}明细',
                )
                if table:
                    components.append(table)
        if metrics:
            components.insert(0, {'type': 'metrics', 'items': metrics})
        if len(metrics) > 1:
            components.append({
                'type': 'chart',
                'chart_type': 'bar',
                'title': '查询指标对比',
                'labels': [item['label'] for item in metrics],
                'datasets': [{
                    'key': 'value',
                    'label': '数值',
                    'data': [item['value'] for item in metrics],
                }],
            })
        return components

    def _build_table_component(self, rows: list[dict], title: str) -> Dict[str, Any] | None:
        safe_rows = [dict(row) for row in rows if isinstance(row, dict)]
        columns = self._infer_component_columns(safe_rows)
        if not columns:
            return None
        column_keys = [column['key'] for column in columns]
        return {
            'type': 'table',
            'title': title,
            'columns': columns,
            'rows': [
                {key: row.get(key) for key in column_keys}
                for row in safe_rows[:50]
            ],
        }

    def _infer_component_columns(self, rows: list[dict]) -> list[dict]:
        keys = []
        for row in rows[:20]:
            for key, value in row.items():
                if (
                        key == 'id' or
                        key.endswith('_id') or
                        isinstance(value, (dict, list, tuple, set))):
                    continue
                if key not in keys:
                    keys.append(key)
        preferred = [
            key for key in ('name', 'title', 'code', 'status', 'belong_to')
            if key in keys
        ]
        ordered = preferred + [key for key in keys if key not in preferred]
        return [{
            'key': key,
            'label': self._component_column_label(key),
            'format': self._field_format(key),
        } for key in ordered[:10]]

    def _component_column_label(self, key: str) -> str:
        if key.endswith('_count'):
            return f'{self._get_resource_display_name(key[:-6])}数量'
        for suffix in ('_amount', '_cost', '_hours', '_quantity', '_budget'):
            if key.endswith(suffix):
                resource = key[:-len(suffix)]
                return f'{self._get_resource_display_name(resource)}{self._field_display_name(suffix[1:])}'
        labels = {
            'name': '名称', 'title': '标题', 'code': '编号', 'status': '状态',
            'belong_to': '负责人', 'address': '地址', 'progress': '进度',
            'budget': '预算', 'actual_cost': '实际成本', 'amount': '金额',
            'cost': '金额', 'hours': '工时', 'quantity': '数量',
            'available_quantity': '可用数量', 'order_number': '订单编号',
            'contract_number': '合同编号', 'order_date': '订单日期',
            'sign_date': '签订日期', 'create_time': '创建时间',
        }
        return labels.get(key, key.replace('_', ' '))

    @staticmethod
    def _field_display_name(field: str | None) -> str:
        return {
            'amount': '金额', 'cost': '金额', 'budget': '预算',
            'hours': '工时', 'quantity': '数量',
        }.get(field, '数值')

    @staticmethod
    def _field_format(field: str | None) -> str:
        field_text = str(field or '')
        if any(marker in field_text for marker in ('amount', 'cost', 'budget', 'price', 'balance')):
            return 'currency'
        if 'progress' in field_text:
            return 'percent'
        return 'number' if field_text.endswith(('_count', 'count', 'quantity', 'hours')) else 'text'

    def _build_write_confirmation_result(
            self,
            user: User,
            query: str,
            write_intent: Dict[str, Any]) -> Dict[str, Any]:
        from apps.ai.services.confirmation_service import confirmation_service

        intent_result = dict(write_intent or {})
        intent_result['original_query'] = query
        intent_result['requires_confirmation'] = True
        intent_result['message'] = '请确认本次操作，确认后系统将直接执行并保留单条回退记录。'
        confirmation_payload = confirmation_service.build_confirmation_payload(
            intent_result,
            user=user,
        )
        if not confirmation_payload:
            return {
                'success': False,
                'message': '已识别到数据写入意图，但缺少明确的业务类型，请补充要操作的数据。',
                'requires_confirmation': True,
            }
        return {
            'success': True,
            'message': intent_result['message'],
            'requires_confirmation': True,
            'intent': intent_result.get('intent'),
            'action': intent_result.get('action'),
            'data_type': intent_result.get('data_type'),
            'entities': intent_result.get('entities') or {},
            'original_query': query,
            **confirmation_payload,
        }

    @staticmethod
    def _page_slice(entities):
        page = max(int(entities.get('page') or 1), 1)
        page_size = min(max(int(entities.get('page_size') or 5), 1), 100)
        start = (page - 1) * page_size
        return slice(start, start + page_size)

