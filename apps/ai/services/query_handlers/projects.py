# -*- coding: utf-8 -*-
"""projects 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class ProjectsMixin:
    def _extract_project_entities(self, query_lower, entities):
        if '进行中' in query_lower or '在进行' in query_lower:
            entities['status'] = '进行中'
        elif '已完成' in query_lower:
            entities['status'] = '已完成'
        elif '暂停' in query_lower:
            entities['status'] = 'paused'
        elif '未开始' in query_lower or '待开始' in query_lower:
            entities['status'] = 'pending'
        elif '已关闭' in query_lower:
            entities['status'] = 'closed'

    def _filter_project_queryset(self, queryset, user, entities=None):
        entities = entities or {}
        queryset = queryset.filter(delete_time__isnull=True)
        if not getattr(user, 'is_superuser', False):
            permission_filter = (
                models.Q(creator=user) |
                models.Q(manager=user) |
                models.Q(members=user)
            )
            department_id = getattr(user, 'did', None)
            if department_id:
                permission_filter |= models.Q(department_id=department_id)
            queryset = queryset.filter(permission_filter).distinct()
        return self._apply_project_filters(queryset, entities, user)

    def _apply_project_filters(self, queryset, entities, user):
        if entities.get('scope') == 'owned_by_me':
            queryset = queryset.filter(manager=user)

        status = entities.get('status')
        status_mapping = {
            'pending': 1,
            'in_progress': 2,
            'completed': 3,
            'closed': 4,
            'paused': 5,
            '进行中': 2,
            '已完成': 3,
            '已暂停': 5,
        }
        mapped_status = status_mapping.get(status, status if isinstance(status, int) else None)
        if mapped_status is not None:
            queryset = queryset.filter(status=mapped_status)
        return queryset

    def handle_project_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理项目数量查询"""
        from apps.project.models import Project
        queryset = self._filter_project_queryset(Project.objects.all(), user, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'project'
        }

    def handle_project_budget_total(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import Project

        queryset = self._filter_project_queryset(Project.objects.all(), user, entities)
        total_budget = queryset.aggregate(total=models.Sum('budget'))['total'] or 0
        return {
            'type': 'sum',
            'value': total_budget,
            'data_type': 'project',
            'field': 'budget',
        }

    def handle_project_count_in_progress(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理进行中项目数量查询"""
        return self.handle_project_count({**entities, 'status': 'in_progress'}, user)

    def handle_project_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理项目列表查询"""
        from apps.project.models import Project

        queryset = self._filter_project_queryset(
            Project.objects.all().select_related('manager'), user, entities
        )

        manager = entities.get('manager')
        if manager:
            queryset = queryset.filter(manager__username__icontains=manager)

        project_name = entities.get('project_name')
        if project_name:
            queryset = queryset.filter(name__icontains=project_name)

        # 应用排序
        queryset = queryset.order_by('-start_date')  # 默认按开始日期降序排列

        # 应用分页
        page = entities.get('page', 1)
        page_size = entities.get('page_size', get_default_page_size())
        start_index = (page - 1) * page_size
        end_index = start_index + page_size

        projects = queryset[start_index:end_index]
        project_list = [{
            'id': project.id,
            'name': project.name,
            'status': project.status_display,  # 使用status_display属性获取显示名称
            'manager': project.manager.username if project.manager else '',
            'progress': project.progress or 0,
            'start_date': project.start_date.strftime('%Y-%m-%d') if project.start_date else '',
            'end_date': project.end_date.strftime('%Y-%m-%d') if project.end_date else '',
            'create_time': project.create_time.strftime('%Y-%m-%d %H:%M:%S') if project.create_time else '',
            'update_time': project.update_time.strftime('%Y-%m-%d %H:%M:%S') if project.update_time else ''
        } for project in projects]

        return {
            'type': 'list',
            'items': project_list,
            'total': queryset.count(),
            'page': page,
            'page_size': page_size,
            'data_type': 'project'
        }

    def handle_project_list_in_progress(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理进行中项目列表查询"""
        return self.handle_project_list({**entities, 'status': 'in_progress'}, user)

    def handle_project_count_completed(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理已完成项目数量查询"""
        return self.handle_project_count({**entities, 'status': 'completed'}, user)

    def handle_project_count_paused(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理已暂停项目数量查询"""
        return self.handle_project_count({**entities, 'status': 'paused'}, user)

    def handle_project_list_completed(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理已完成项目列表查询"""
        return self.handle_project_list({**entities, 'status': 'completed'}, user)

    def handle_project_progress(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理项目进度查询"""
        from apps.project.models import Project
        queryset = self._filter_project_queryset(Project.objects.all(), user, entities)
        projects = queryset[self._page_slice(entities)]
        project_progress_list = [{
            'id': project.id,
            'name': project.name,
            'progress': project.progress or 0,
            'status': project.status_display  # 使用status_display属性获取显示名称
        } for project in projects]
        return {
            'type': 'list',
            'items': project_progress_list,
            'total': queryset.count(),
            'data_type': 'project',
            'event': 'progress'
        }

    # 发票相关处理函数
    def handle_project_document_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import ProjectDocument

        queryset = self._filter_project_document_queryset(
            ProjectDocument.objects.select_related('project', 'creator'),
            user,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'project_document',
        }

    def handle_project_document_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import ProjectDocument

        queryset = self._filter_project_document_queryset(
            ProjectDocument.objects.select_related(
                'project',
                'creator',
                'project__creator',
                'project__manager',
                'project__department',
            ),
            user,
        )
        items = [{
            'id': item.id,
            'title': item.title,
            'project_name': item.project.name if item.project else '',
            'project_code': item.project.code if item.project else '',
            'creator': item.creator.username if item.creator else '',
            'file_path': item.file_path or '',
            'create_time': item.create_time.strftime('%Y-%m-%d %H:%M') if item.create_time else '',
        } for item in queryset.order_by('-create_time')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'project_document',
        }

    def handle_project_stage_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import ProjectStage
        queryset = ProjectStage.objects.filter(is_active=True)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'project_stage',
        }

    def handle_project_stage_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import ProjectStage
        queryset = ProjectStage.objects.filter(is_active=True).order_by('sort_order', 'name')
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'description': item.description,
            'sort_order': item.sort_order,
            'is_active': item.is_active,
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'project_stage',
        }

    def handle_project_category_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import ProjectCategory
        queryset = ProjectCategory.objects.filter(is_active=True)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'project_category',
        }

    def handle_project_category_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.project.models import ProjectCategory
        queryset = ProjectCategory.objects.filter(is_active=True).order_by('sort_order', 'name')
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'description': item.description,
            'color': item.color,
            'sort_order': item.sort_order,
            'is_active': item.is_active,
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'project_category',
        }

    def _filter_project_document_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset

        user_dept_id = self._get_user_department_id(user)
        permission_q = (
            Q(creator=user) |
            Q(project__creator=user) |
            Q(project__manager=user) |
            Q(project__members=user)
        )
        if user_dept_id:
            permission_q |= Q(project__department_id=user_dept_id)

        return queryset.filter(
            permission_q,
            delete_time__isnull=True,
        ).distinct()

