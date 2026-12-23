# -*- coding: utf-8 -*-
"""work_records 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class WorkRecordsMixin:
    def handle_work_record_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import WorkRecord
        queryset = WorkRecord.objects.filter(user=user)
        queryset = self._apply_work_record_filters(queryset, entities)
        return {
            "type": "count",
            "value": queryset.count(),
            "data_type": "work_record"
        }

    def handle_work_record_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import WorkRecord
        queryset = WorkRecord.objects.filter(user=user)
        queryset = self._apply_work_record_filters(queryset, entities)
        items = [{
            "id": r.id,
            "title": r.title,
            "work_type": r.work_type_display if hasattr(r, "work_type_display") else r.work_type,
            "work_date": r.work_date.strftime("%Y-%m-%d") if r.work_date else "",
            "duration": r.duration
        } for r in queryset.order_by("-work_date", "-start_time")[self._page_slice(entities)]]
        return {
            "type": "list",
            "items": items,
            "total": queryset.count(),
            "data_type": "work_record"
        }

    def handle_work_report_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import WorkReport
        queryset = WorkReport.objects.filter(user=user)
        queryset = self._apply_work_report_filters(queryset, entities)
        return {
            "type": "count",
            "value": queryset.count(),
            "data_type": "work_report"
        }

    def handle_work_report_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import WorkReport
        queryset = WorkReport.objects.filter(user=user)
        queryset = self._apply_work_report_filters(queryset, entities)
        items = [{
            "id": r.id,
            "title": r.title,
            "report_type": r.report_type_display if hasattr(r, "report_type_display") else r.report_type,
            "report_date": r.report_date.strftime("%Y-%m-%d") if r.report_date else "",
            "is_submitted": r.is_submitted
        } for r in queryset.order_by("-report_date")[self._page_slice(entities)]]
        return {
            "type": "list",
            "items": items,
            "total": queryset.count(),
            "data_type": "work_report"
        }



    def _extract_work_record_entities(self, query_lower, entities):
        if '今天' in query_lower:
            entities['time_range'] = 'today'
        elif any(keyword in query_lower for keyword in ['本周', '这周']):
            entities['time_range'] = 'this_week'
        elif any(keyword in query_lower for keyword in ['上周', '上一周']):
            entities['time_range'] = 'last_week'

        if '项目' in query_lower:
            entities['work_type'] = 'project'
        elif '会议' in query_lower:
            entities['work_type'] = 'meeting'
        elif '培训' in query_lower or '学习' in query_lower:
            entities['work_type'] = 'training'
        elif '日常' in query_lower:
            entities['work_type'] = 'daily'

    def _extract_work_report_entities(self, query_lower, entities):
        has_submission_status = False
        if any(keyword in query_lower for keyword in ['已提交', '已上交']):
            entities['is_submitted'] = True
            has_submission_status = True
        elif any(keyword in query_lower for keyword in ['草稿', '未提交']):
            entities['is_submitted'] = False
            has_submission_status = True

        if has_submission_status:
            if '日报' in query_lower:
                entities['report_type'] = 'daily'
            elif '周报' in query_lower:
                entities['report_type'] = 'weekly'
            elif '月报' in query_lower:
                entities['report_type'] = 'monthly'

    def handle_work_type_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import WorkType
        queryset = WorkType.objects.filter(is_active=True)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'work_type',
        }

    def handle_work_type_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import WorkType
        queryset = WorkType.objects.filter(is_active=True).order_by('sort_order', 'name')
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'description': item.description,
            'hourly_rate': str(item.hourly_rate) if item.hourly_rate is not None else '',
            'sort_order': item.sort_order,
            'is_active': item.is_active,
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'work_type',
        }

    def handle_workhour_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import WorkHour

        queryset = self._filter_workhour_queryset(
            WorkHour.objects.select_related('user', 'task', 'task__project'),
            user,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'workhour',
        }

    def handle_workhour_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import WorkHour

        queryset = self._filter_workhour_queryset(
            WorkHour.objects.select_related('user', 'task', 'task__project'),
            user,
        )
        items = [{
            'id': item.id,
            'user_name': item.user.username if item.user else '',
            'task_title': item.task.title if item.task else '',
            'project_name': item.task.project.name if item.task and item.task.project else '无项目',
            'work_date': item.work_date.strftime('%Y-%m-%d') if item.work_date else '',
            'hours': item.hours,
            'description': item.description,
        } for item in queryset.order_by('-work_date', '-create_time')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'workhour',
        }

    def _filter_workhour_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset
        return queryset.filter(
            Q(user=user) |
            Q(task__assignee=user) |
            Q(task__creator=user) |
            Q(task__project__manager=user)
        ).distinct()

