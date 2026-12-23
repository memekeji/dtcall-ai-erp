# -*- coding: utf-8 -*-
"""approval 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class ApprovalMixin:
    def _extract_approval_detail_entities(self, query_lower, entities, data_type):
        self._extract_time_range_entities(query_lower, entities)
        if data_type in {'approval_type', 'approval_flow'}:
            self._extract_enabled_status_entities(query_lower, entities)
            return

        flow_match = re.search(r'([\u4e00-\u9fffA-Za-z0-9_-]+)审批流程', query_lower)
        if flow_match:
            entities['flow_name'] = flow_match.group(1)

        flow_id_match = re.search(r'流程\s*(\d+)', query_lower)
        if flow_id_match:
            entities['flow_id'] = int(flow_id_match.group(1))

        if data_type == 'approval_step':
            step_type_mapping = {
                'condition': ['条件步骤', '条件节点', '条件审批', '条件分支'],
                'department_head': ['部门负责人', '主管审批'],
                'specific_user': ['指定用户', '指定审批人'],
                'cc': ['抄送'],
                'notification': ['通知节点', '通知步骤'],
                'countersign': ['会签'],
                'orsign': ['或签'],
                'execute': ['办理节点', '执行节点', '办理步骤'],
                'external': ['外部审批'],
            }
            for step_type, keywords in step_type_mapping.items():
                if any(keyword in query_lower for keyword in keywords):
                    entities['step_type'] = step_type
                    break
            return

        if data_type == 'approval_record':
            action_mapping = {
                'approve': ['通过', '同意', '批准'],
                'reject': ['拒绝', '驳回'],
                'return': ['退回'],
                'withdraw': ['撤回'],
                'transfer': ['转办', '转交'],
                'delegate': ['委托'],
                'urge': ['催办'],
                'timeout': ['超时'],
                'force_end': ['强制结束'],
                'archive': ['归档'],
            }
            for action, keywords in action_mapping.items():
                if any(keyword in query_lower for keyword in keywords):
                    entities['action'] = action
                    break
            return

        if data_type == 'approval_flow_edge':
            edge_type_mapping = {
                'condition': ['条件连线', '条件流转', '条件分支'],
                'success': ['通过连线', '通过路径'],
                'reject': ['拒绝连线', '驳回路径'],
                'return': ['退回连线', '退回路径'],
            }
            for edge_type, keywords in edge_type_mapping.items():
                if any(keyword in query_lower for keyword in keywords):
                    entities['edge_type'] = edge_type
                    break

    def handle_approval_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import Approval
        queryset = self._filter_approval_queryset(Approval.objects.all(), user)
        if entities.get('scope') == 'created_by_me':
            queryset = queryset.filter(applicant_id=getattr(user, 'id', None))
        queryset = self._apply_approval_filters(queryset, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'approval',
        }

    def handle_approval_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import Approval
        queryset = self._filter_approval_queryset(
            Approval.objects.select_related('flow', 'reviewer'),
            user,
        )
        if entities.get('scope') == 'created_by_me':
            queryset = queryset.filter(applicant_id=getattr(user, 'id', None))
        queryset = self._apply_approval_filters(queryset, entities)
        items = []
        for item in queryset.order_by('-create_time')[self._page_slice(entities)]:
            items.append({
                'id': item.id,
                'title': item.title,
                'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
                'applicant': item.applicant_id,
                'reviewer': item.reviewer.username if item.reviewer else '',
            })
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'approval',
        }

    def handle_approval_type_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalType
        queryset = self._apply_approval_type_filters(ApprovalType.objects.all(), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'approval_type',
            'status': entities.get('status'),
        }

    def handle_approval_type_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalType
        queryset = self._apply_approval_type_filters(ApprovalType.objects.all(), entities)
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'status': '启用' if item.is_active else '停用',
            'description': item.description or '',
        } for item in queryset.order_by('sort_order', 'name')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'approval_type',
            'status': entities.get('status'),
        }

    def handle_approval_step_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalStep
        queryset = self._apply_approval_step_filters(
            ApprovalStep.objects.select_related('flow', 'approver').all(),
            entities,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'approval_step',
            'status': entities.get('step_type'),
        }

    def handle_approval_step_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalStep
        queryset = self._apply_approval_step_filters(
            ApprovalStep.objects.select_related('flow', 'approver').all(),
            entities,
        )
        items = [{
            'id': item.id,
            'step_name': item.step_name,
            'flow': item.flow.name if item.flow else '',
            'step_type': item.get_step_type_display() if hasattr(item, 'get_step_type_display') else item.step_type,
            'step_order': item.step_order,
            'approver': item.approver.username if item.approver else '',
        } for item in queryset.order_by('flow__name', 'step_order', 'id')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'approval_step',
            'status': entities.get('step_type'),
        }

    def handle_approval_record_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import Approval, ApprovalRecord

        queryset = ApprovalRecord.objects.select_related('approval', 'handler').all()
        if not getattr(user, 'is_superuser', False):
            approval_ids = self._filter_approval_queryset(Approval.objects.all(), user).values_list('id', flat=True)
            queryset = queryset.filter(approval_id__in=approval_ids)
        queryset = self._apply_approval_record_filters(queryset, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'approval_record',
            'status': entities.get('action'),
        }

    def handle_approval_record_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import Approval, ApprovalRecord

        queryset = ApprovalRecord.objects.select_related('approval', 'handler').all()
        if not getattr(user, 'is_superuser', False):
            approval_ids = self._filter_approval_queryset(Approval.objects.all(), user).values_list('id', flat=True)
            queryset = queryset.filter(approval_id__in=approval_ids)
        queryset = self._apply_approval_record_filters(queryset, entities)
        items = [{
            'id': item.id,
            'approval_title': item.approval.title if item.approval else '未知审批',
            'step_name': item.step_name,
            'action': item.get_action_display() if hasattr(item, 'get_action_display') else item.action,
            'handler': item.handler.username if item.handler else '',
        } for item in queryset.order_by('-create_time', '-id')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'approval_record',
            'status': entities.get('action'),
        }

    def handle_approval_flow_edge_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalFlowEdge

        queryset = self._apply_approval_flow_edge_filters(
            ApprovalFlowEdge.objects.select_related('flow', 'from_step', 'to_step').all(),
            entities,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'approval_flow_edge',
            'status': entities.get('edge_type'),
        }

    def handle_approval_flow_edge_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalFlowEdge

        queryset = self._apply_approval_flow_edge_filters(
            ApprovalFlowEdge.objects.select_related('flow', 'from_step', 'to_step').all(),
            entities,
        )
        items = [{
            'id': item.id,
            'flow': item.flow.name if item.flow else '',
            'from_node': item.from_step.step_name if item.from_step else item.from_node,
            'to_node': item.to_step.step_name if item.to_step else item.to_node,
            'edge_type': item.get_edge_type_display() if hasattr(item, 'get_edge_type_display') else item.edge_type,
            'label': item.label or '',
        } for item in queryset.order_by('flow__name', 'sort_order', 'id')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'approval_flow_edge',
            'status': entities.get('edge_type'),
        }

    def handle_approval_flow_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalFlow
        queryset = self._apply_approval_type_filters(ApprovalFlow.objects.all(), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'approval_flow',
        }

    def handle_approval_flow_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalFlow
        queryset = self._apply_approval_type_filters(
            ApprovalFlow.objects.select_related('approval_type').all(),
            entities,
        )
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'status': '启用' if item.is_active else '停用',
        } for item in queryset.order_by('-created_at')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'approval_flow',
        }

    def handle_approval_task_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalTask
        queryset = self._filter_approval_task_queryset(ApprovalTask.objects.all(), user)
        queryset = self._apply_approval_task_filters(queryset, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'approval_task',
            'status': entities.get('status'),
        }

    def handle_approval_task_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.approval.models import ApprovalTask
        queryset = self._filter_approval_task_queryset(
            ApprovalTask.objects.select_related('approval', 'handler', 'step'),
            user,
        )
        queryset = self._apply_approval_task_filters(queryset, entities)
        items = []
        for item in queryset.order_by('-created_at')[self._page_slice(entities)]:
            items.append({
                'id': item.id,
                'title': item.approval.title if item.approval else '未知审批',
                'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
                'handler': item.handler.username if item.handler else '',
            })
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'approval_task',
            'status': entities.get('status'),
        }

    def _filter_approval_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset
        return queryset.filter(
            Q(applicant_id=getattr(user, 'id', None)) |
            Q(reviewer=user) |
            Q(tasks__handler=user)
        ).distinct()

    def _apply_approval_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'ongoing':
            queryset = queryset.filter(status__in=[0, 1])
        elif status == 'approved':
            queryset = queryset.filter(status=2)
        elif status == 'rejected':
            queryset = queryset.filter(status=3)
        elif status == 'cancelled':
            queryset = queryset.filter(status=4)
        return queryset

    def _apply_approval_type_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'active':
            queryset = queryset.filter(is_active=True)
        elif status == 'inactive':
            queryset = queryset.filter(is_active=False)
        keyword = entities.get('keyword') or entities.get('name')
        if keyword:
            queryset = queryset.filter(name__icontains=keyword)
        return queryset

    def _apply_approval_step_filters(self, queryset, entities):
        step_type = entities.get('step_type')
        if step_type:
            queryset = queryset.filter(step_type=step_type)
        flow_id = entities.get('flow_id')
        if flow_id:
            queryset = queryset.filter(flow_id=flow_id)
        flow_name = entities.get('flow_name')
        if flow_name:
            queryset = queryset.filter(flow__name__icontains=flow_name)
        return queryset

    def _apply_approval_record_filters(self, queryset, entities):
        action = entities.get('action')
        if action:
            queryset = queryset.filter(action=action)
        flow_name = entities.get('flow_name')
        if flow_name:
            queryset = queryset.filter(approval__flow__name__icontains=flow_name)
        return self._apply_datetime_range_filter(queryset, entities, 'create_time')

    def _apply_approval_flow_edge_filters(self, queryset, entities):
        edge_type = entities.get('edge_type')
        if edge_type:
            queryset = queryset.filter(edge_type=edge_type)
        flow_id = entities.get('flow_id')
        if flow_id:
            queryset = queryset.filter(flow_id=flow_id)
        flow_name = entities.get('flow_name')
        if flow_name:
            queryset = queryset.filter(flow__name__icontains=flow_name)
        return queryset

    def _filter_approval_task_queryset(self, queryset, user):
        if getattr(user, 'is_superuser', False):
            return queryset
        return queryset.filter(handler=user)

    def _apply_approval_task_filters(self, queryset, entities):
        status = entities.get('status')
        if status in {'pending', '待处理', '待审批'}:
            queryset = queryset.filter(status='pending')
        elif status in {'completed', '已审批', '已处理'}:
            queryset = queryset.filter(status='completed')
        elif status == 'cancelled':
            queryset = queryset.filter(status='cancelled')
        return queryset

