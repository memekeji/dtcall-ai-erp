# -*- coding: utf-8 -*-
"""production 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class ProductionMixin:
    def _extract_production_detail_entities(self, query_lower, entities, data_type):
        self._extract_time_range_entities(query_lower, entities)
        if data_type in {'procedureset', 'bom'}:
            self._extract_enabled_status_entities(query_lower, entities)
            return
        if data_type == 'process':
            status_mapping = {
                'pending': ['待审核'],
                'approved': ['已审核'],
                'in_progress': ['执行中', '进行中'],
                'completed': ['已完成'],
                'cancelled': ['已取消'],
            }
            for status, keywords in status_mapping.items():
                if any(keyword in query_lower for keyword in keywords):
                    entities['status'] = status
                    break
            return
        if data_type == 'quality_check':
            if any(keyword in query_lower for keyword in ['不合格', '异常质检']):
                entities['status'] = 'unqualified'
            elif any(keyword in query_lower for keyword in ['合格']):
                entities['status'] = 'qualified'
            elif any(keyword in query_lower for keyword in ['待检']):
                entities['status'] = 'pending'
            return
        if data_type == 'datacollection':
            if any(keyword in query_lower for keyword in ['异常', '超标', '不正常']):
                entities['status'] = 'abnormal'
            elif any(keyword in query_lower for keyword in ['正常', '合规']):
                entities['status'] = 'normal'

    def handle_production_plan_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理生产计划数量查询"""
        from apps.production.access import production_plan_scope
        queryset = self._apply_production_plan_filters(production_plan_scope(user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'production_plan'
        }

    def handle_production_plan_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理生产计划列表查询"""
        from apps.production.access import production_plan_scope
        queryset = self._apply_production_plan_filters(production_plan_scope(user).select_related('product'), entities)
        plans = queryset[self._page_slice(entities)]
        plan_list = [{
            'id': plan.id,
            'code': plan.code,
            'name': plan.name,
            'status': plan.status_display,
            'product': plan.product.name if plan.product else ''
        } for plan in plans]
        return {
            'type': 'list',
            'items': plan_list,
            'total': queryset.count(),
            'data_type': 'production_plan'
        }

    def handle_production_task_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理生产任务数量查询"""
        from apps.production.access import production_task_scope
        queryset = self._apply_production_task_filters(production_task_scope(user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'production_task'
        }

    def handle_production_task_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理生产任务列表查询"""
        from apps.production.access import production_task_scope
        queryset = self._apply_production_task_filters(
            production_task_scope(user).select_related('procedure'),
            entities,
        )
        tasks = queryset[self._page_slice(entities)]
        task_list = [{
            'id': task.id,
            'code': task.code,
            'name': task.name,
            'status': task.status_display,
            'procedure': task.procedure.name,
            'completion_rate': task.completion_rate
        } for task in tasks]
        return {
            'type': 'list',
            'items': task_list,
            'total': queryset.count(),
            'data_type': 'production_task'
        }

    def handle_production_equipment_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理生产设备数量查询"""
        from apps.production.access import production_record_scope
        from apps.production.models import Equipment
        queryset = self._apply_production_equipment_filters(
            production_record_scope(user, Equipment), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'production_equipment'
        }

    def handle_production_equipment_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理生产设备列表查询"""
        from apps.production.access import production_record_scope
        from apps.production.models import Equipment
        queryset = self._apply_production_equipment_filters(
            production_record_scope(user, Equipment).select_related('department'),
            entities,
        )
        equipments = queryset[self._page_slice(entities)]
        equipment_list = [{
            'id': equipment.id,
            'code': equipment.code,
            'name': equipment.name,
            'status': equipment.status_display,
            'department': equipment.department.name if equipment.department else ''
        } for equipment in equipments]
        return {
            'type': 'list',
            'items': equipment_list,
            'total': queryset.count(),
            'data_type': 'production_equipment'
        }

    def handle_production_procedure_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理生产工序数量查询"""
        from apps.production.access import production_record_scope
        from apps.production.models import ProductionProcedure
        count = production_record_scope(user, ProductionProcedure).count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'production_procedure'
        }

    def handle_production_procedure_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理生产工序列表查询"""
        from apps.production.access import production_record_scope
        from apps.production.models import ProductionProcedure
        queryset = production_record_scope(user, ProductionProcedure).select_related('department')
        procedures = queryset[self._page_slice(entities)]
        procedure_list = [{
            'id': procedure.id,
            'code': procedure.code,
            'name': procedure.name,
            'standard_time': procedure.standard_time,
            'department': procedure.department.name if procedure.department else ''
        } for procedure in procedures]
        return {
            'type': 'list',
            'items': procedure_list,
            'total': queryset.count(),
            'data_type': 'production_procedure'
        }

    def handle_procedureset_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_record_scope
        from apps.production.models import ProcedureSet

        queryset = self._apply_active_status_filter(
            production_record_scope(user, ProcedureSet), entities, 'status')
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'procedureset',
            'status': entities.get('status'),
        }

    def handle_procedureset_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_record_scope
        from apps.production.models import ProcedureSet

        queryset = self._apply_active_status_filter(
            production_record_scope(user, ProcedureSet), entities, 'status')
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'status': '启用' if item.status else '停用',
            'total_time': item.total_time,
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'procedureset',
            'status': entities.get('status'),
        }

    def handle_bom_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_bom_scope
        from apps.production.models import BOM

        queryset = self._apply_active_status_filter(
            production_bom_scope(user), entities, 'status')
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'bom',
            'status': entities.get('status'),
        }

    def handle_bom_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_bom_scope
        from apps.production.models import BOM

        queryset = self._apply_active_status_filter(
            production_bom_scope(user).select_related('product', 'creator'),
            entities,
            'status',
        )
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'status': '启用' if item.status else '停用',
            'product': getattr(getattr(item, 'product', None), 'name', ''),
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'bom',
            'status': entities.get('status'),
        }

    def handle_process_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_route_scope
        from apps.production.models import ProcessRoute

        queryset = self._apply_process_filters(production_route_scope(user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'process',
            'status': entities.get('status'),
        }

    def handle_process_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_route_scope
        from apps.production.models import ProcessRoute

        queryset = self._apply_process_filters(
            production_route_scope(user).select_related('product'), entities)
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'status': item.status_display,
            'product': getattr(getattr(item, 'product', None), 'name', ''),
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'process',
            'status': entities.get('status'),
        }

    def handle_quality_check_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_record_scope
        from apps.production.models import QualityCheck

        queryset = self._apply_quality_check_filters(
            production_record_scope(user, QualityCheck).select_related('task'),
            entities,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'quality_check',
            'status': entities.get('status'),
        }

    def handle_quality_check_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_record_scope
        from apps.production.models import QualityCheck

        queryset = self._apply_quality_check_filters(
            production_record_scope(user, QualityCheck).select_related('task', 'created_by'),
            entities,
        )
        items = [{
            'id': item.id,
            'task': getattr(getattr(item, 'task', None), 'name', ''),
            'result': item.result_display if hasattr(item, 'result_display') else item.result,
            'check_time': item.check_time.strftime('%Y-%m-%d %H:%M') if item.check_time else '',
            'inspector': getattr(getattr(item, 'created_by', None), 'username', ''),
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'quality_check',
            'status': entities.get('status'),
        }

    def handle_datacollection_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_record_scope
        from apps.production.models import DataCollection

        queryset = self._apply_datacollection_filters(
            production_record_scope(user, DataCollection).select_related('task', 'equipment'),
            entities,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'datacollection',
            'status': entities.get('status'),
        }

    def handle_datacollection_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.production.access import production_record_scope
        from apps.production.models import DataCollection

        queryset = self._apply_datacollection_filters(
            production_record_scope(user, DataCollection).select_related(
                'task', 'equipment', 'created_by'),
            entities,
        )
        items = [{
            'id': item.id,
            'parameter_name': item.parameter_name,
            'parameter_value': item.parameter_value,
            'unit': item.unit,
            'equipment': getattr(getattr(item, 'equipment', None), 'name', ''),
            'task': getattr(getattr(item, 'task', None), 'name', ''),
            'status': '正常' if item.is_normal else '异常',
            'collect_time': item.collect_time.strftime('%Y-%m-%d %H:%M') if item.collect_time else '',
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'datacollection',
            'status': entities.get('status'),
        }

