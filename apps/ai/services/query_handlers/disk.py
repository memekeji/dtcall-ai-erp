# -*- coding: utf-8 -*-
"""disk 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class DiskMixin:
    def handle_disk_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.disk.models import DiskFile
        queryset = self._filter_disk_file_queryset(DiskFile.objects.filter(delete_time__isnull=True), user)
        queryset = self._apply_disk_filters(queryset, entities, user)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'disk',
        }

    def handle_disk_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.disk.models import DiskFile
        queryset = self._filter_disk_file_queryset(
            DiskFile.objects.select_related('folder', 'owner', 'department').filter(delete_time__isnull=True),
            user,
        )
        queryset = self._apply_disk_filters(queryset, entities, user)
        status = entities.get('status')
        items = list(queryset.order_by('-update_time')[self._page_slice(entities)])
        disk_items = [{
            'id': item.id,
            'name': item.name,
            'folder': item.folder.name if item.folder else '',
            'owner': item.owner.username if item.owner else '',
            'is_public': item.is_public,
            'size': item.get_size_display() if hasattr(item, 'get_size_display') else '',
        } for item in items]
        return {
            'type': 'list',
            'items': disk_items,
            'total': queryset.count(),
            'data_type': 'disk',
            'status': status,
        }

    def handle_disk_folder_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.disk.models import DiskFolder
        queryset = self._filter_disk_folder_queryset(
            DiskFolder.objects.filter(delete_time__isnull=True),
            user,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'disk_folder',
        }

    def handle_disk_folder_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.disk.models import DiskFolder
        queryset = self._filter_disk_folder_queryset(
            DiskFolder.objects.select_related('parent', 'owner', 'department').filter(delete_time__isnull=True),
            user,
        )
        items = [{
            'id': item.id,
            'name': item.name,
            'folder': item.parent.name if item.parent else '',
            'owner': item.owner.username if item.owner else '',
            'is_public': item.is_public,
        } for item in queryset.order_by('-update_time')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'disk_folder',
        }

    def handle_disk_share_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.disk.models import DiskShare
        queryset = self._filter_disk_share_queryset(DiskShare.objects.all(), user)
        if entities.get('scope') == 'created_by_me':
            queryset = queryset.filter(creator=user)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'disk_share',
        }

    def handle_disk_share_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.disk.models import DiskShare
        queryset = self._filter_disk_share_queryset(
            DiskShare.objects.select_related('file', 'folder', 'creator'),
            user,
        )
        if entities.get('scope') == 'created_by_me':
            queryset = queryset.filter(creator=user)
        items = list(queryset.order_by('-create_time')[self._page_slice(entities)])
        share_items = []
        for item in items:
            source = item.file.name if item.file else (item.folder.name if item.folder else '')
            share_items.append({
                'id': item.id,
                'name': source or '未知',
                'permission_type': item.permission_type,
                'share_type': item.share_type,
                'is_active': item.is_active,
                'creator': item.creator.username if item.creator else '',
            })
        return {
            'type': 'list',
            'items': share_items,
            'total': queryset.count(),
            'data_type': 'disk_share',
        }

    def _apply_disk_filters(self, queryset, entities, user):
        from django.db.models import Q

        scope = entities.get('scope')
        if scope == 'shared_to_me':
            user_dept_id = self._get_user_department_id(user)
            scope_filter = Q(shared_users__id=user.id) | Q(folder__shared_users__id=user.id)
            if user_dept_id:
                scope_filter |= Q(shared_departments__id=user_dept_id) | Q(folder__shared_departments__id=user_dept_id)
            queryset = queryset.filter(scope_filter).exclude(owner=user).distinct()

        status = entities.get('status')
        if status == 'starred':
            queryset = queryset.filter(is_starred=True)
        return queryset

    def _filter_disk_folder_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset

        user_dept_id = self._get_user_department_id(user)
        return queryset.filter(
            Q(owner=user) |
            Q(shared_users__id=user.id) |
            (Q(shared_departments__id=user_dept_id) if user_dept_id else Q()) |
            Q(parent__shared_users__id=user.id) |
            (Q(parent__shared_departments__id=user_dept_id) if user_dept_id else Q())
        ).distinct()

    def _filter_disk_file_queryset(self, queryset, user):
        from django.db.models import Q
        from apps.disk.models import DiskFolder

        if getattr(user, 'is_superuser', False):
            return queryset

        user_dept_id = self._get_user_department_id(user)
        shared_folder_ids = list(
            DiskFolder.objects.filter(
                Q(shared_users__id=user.id) |
                Q(shared_departments__id=user_dept_id) if user_dept_id else Q(shared_users__id=user.id)
            ).values_list('id', flat=True).distinct()
        )
        return queryset.filter(
            Q(owner=user) |
            Q(shared_users__id=user.id) |
            (Q(shared_departments__id=user_dept_id) if user_dept_id else Q()) |
            Q(folder__shared_users__id=user.id) |
            (Q(folder__shared_departments__id=user_dept_id) if user_dept_id else Q()) |
            Q(folder__id__in=shared_folder_ids)
        ).distinct()

    def _filter_disk_share_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset
        user_dept_id = self._get_user_department_id(user)
        return queryset.filter(
            Q(creator=user) |
            Q(file__owner=user) |
            Q(folder__owner=user) |
            Q(file__shared_users__id=user.id) |
            Q(folder__shared_users__id=user.id) |
            (Q(file__shared_departments__id=user_dept_id) if user_dept_id else Q()) |
            (Q(folder__shared_departments__id=user_dept_id) if user_dept_id else Q())
        ).distinct()

