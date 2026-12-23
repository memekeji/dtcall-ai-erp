# -*- coding: utf-8 -*-
"""tasks_messages 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class TasksMessagesMixin:
    def handle_task_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.task.models import Task
        queryset = self._filter_task_queryset(Task.objects.all(), user)
        queryset = self._apply_task_filters(queryset, entities, user)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'task',
        }

    def handle_task_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.task.models import Task
        queryset = self._filter_task_queryset(Task.objects.select_related('assignee'), user)
        queryset = self._apply_task_filters(queryset, entities, user)
        items = [{
            'id': item.id,
            'title': item.title,
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
            'assignee': item.assignee.username if item.assignee else '',
        } for item in queryset.order_by('-created_at')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'task',
        }

    def handle_message_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.message.models import Message
        queryset = self._filter_message_queryset(Message.objects.filter(is_active=True), user)
        if entities.get('status') == 'unread':
            queryset = queryset.filter(user_relations__user=user, user_relations__is_read=False)
        elif entities.get('status') == 'read':
            queryset = queryset.filter(user_relations__user=user, user_relations__is_read=True)
        elif entities.get('status') == 'starred':
            queryset = queryset.filter(user_relations__user=user, user_relations__is_starred=True)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'message',
            'status': entities.get('status'),
        }

    def handle_message_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.message.models import Message, MessageUserRelation
        queryset = self._filter_message_queryset(
            Message.objects.select_related('sender').filter(is_active=True),
            user,
        )
        if entities.get('status') == 'unread':
            queryset = queryset.filter(user_relations__user=user, user_relations__is_read=False)
        elif entities.get('status') == 'read':
            queryset = queryset.filter(user_relations__user=user, user_relations__is_read=True)
        elif entities.get('status') == 'starred':
            queryset = queryset.filter(user_relations__user=user, user_relations__is_starred=True)
        message_ids = list(queryset.values_list('id', flat=True)[self._page_slice(entities)])
        relation_map = {
            relation.message_id: relation
            for relation in MessageUserRelation.objects.filter(user=user, message_id__in=message_ids)
        } if message_ids else {}
        items_queryset = queryset.filter(id__in=message_ids).order_by('-created_at') if message_ids else queryset.none()
        items = [{
            'id': item.id,
            'title': item.title,
            'sender': item.sender.username if item.sender else '',
            'is_read': relation_map.get(item.id).is_read if relation_map.get(item.id) else False,
            'is_starred': relation_map.get(item.id).is_starred if relation_map.get(item.id) else False,
        } for item in items_queryset]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'message',
            'status': entities.get('status'),
        }

    def handle_notice_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Notice

        queryset = self._filter_notice_queryset(Notice.objects.all(), user)
        queryset = self._apply_notice_filters(queryset, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'notice',
            'status': entities.get('status'),
        }

    def handle_notice_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Notice

        queryset = self._filter_notice_queryset(
            Notice.objects.select_related('author').prefetch_related('target_users', 'target_departments'),
            user,
        )
        queryset = self._apply_notice_filters(queryset, entities)
        items = [{
            'id': item.id,
            'title': item.title,
            'notice_type': item.get_notice_type_display() if hasattr(item, 'get_notice_type_display') else item.notice_type,
            'author': item.author.username if item.author else '',
            'is_published': item.is_published,
            'is_top': item.is_top,
            'publish_time': item.publish_time.strftime('%Y-%m-%d %H:%M') if item.publish_time else '',
        } for item in queryset.order_by('-is_top', '-publish_time', '-created_at')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'notice',
            'status': entities.get('status'),
        }

    def _filter_task_queryset(self, queryset, user):
        if getattr(user, 'is_superuser', False):
            return queryset
        return queryset.filter(assignee_id=getattr(user, 'id', None))

    def _apply_task_filters(self, queryset, entities, user):
        scope = entities.get('scope')
        if scope == 'owned_by_me':
            queryset = queryset.filter(assignee_id=getattr(user, 'id', None))

        status = entities.get('status')
        if status == 'completed':
            queryset = queryset.filter(status=1)
        elif status in {'pending', 'todo'}:
            queryset = queryset.filter(status=0)
        return queryset

    def _filter_message_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset
        return queryset.filter(
            Q(user=user) |
            Q(is_broadcast=True) |
            Q(user_relations__user=user)
        ).distinct()

    def _filter_notice_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset

        user_dept_id = self._get_user_department_id(user)
        now = timezone.now()
        published_scope = (
            Q(is_published=True) &
            (Q(expire_time__isnull=True) | Q(expire_time__gte=now)) &
            (
                Q(target_users__id=user.id) |
                (Q(target_departments__id=user_dept_id) if user_dept_id else Q(pk__in=[])) |
                (Q(target_users__isnull=True) & Q(target_departments__isnull=True))
            )
        )
        return queryset.filter(
            Q(author=user) |
            published_scope
        ).distinct()

