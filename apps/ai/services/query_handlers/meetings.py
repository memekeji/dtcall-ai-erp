# -*- coding: utf-8 -*-
"""meetings 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class MeetingsMixin:
    def _extract_meeting_room_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['可用', '启用', '正常', '空闲']):
            entities['status'] = 'active'
        elif any(keyword in query_lower for keyword in ['停用', '禁用', '不可用']):
            entities['status'] = 'inactive'
        if '投影' in query_lower:
            entities['has_projector'] = True
        if '白板' in query_lower:
            entities['has_whiteboard'] = True
        if '电视' in query_lower:
            entities['has_tv'] = True
        if '电话' in query_lower:
            entities['has_phone'] = True
        if any(keyword in query_lower for keyword in ['wifi', 'wi-fi', '无线']):
            entities['has_wifi'] = True

    def _extract_meeting_reservation_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['待审核', '待审批', '待处理']):
            entities['status'] = 'pending'
        elif any(keyword in query_lower for keyword in ['已通过', '审核通过', '审批通过']):
            entities['status'] = 'approved'
        elif any(keyword in query_lower for keyword in ['已拒绝', '已驳回', '审核不通过', '审批不通过']):
            entities['status'] = 'rejected'
        elif any(keyword in query_lower for keyword in ['已取消', '已撤销']):
            entities['status'] = 'cancelled'

        if '今天' in query_lower:
            entities['time_range'] = 'today'
        elif any(keyword in query_lower for keyword in ['本周', '这周']):
            entities['time_range'] = 'this_week'
        elif any(keyword in query_lower for keyword in ['上周', '上一周']):
            entities['time_range'] = 'last_week'

    def handle_meeting_room_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.oa.models import MeetingRoom

        queryset = self._apply_meeting_room_filters(
            MeetingRoom.objects.filter(is_deleted=False),
            entities,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'meeting_room',
        }

    def handle_meeting_room_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.oa.models import MeetingRoom

        queryset = self._apply_meeting_room_filters(
            MeetingRoom.objects.select_related('manager').filter(is_deleted=False),
            entities,
        )
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'location': item.location,
            'capacity': item.capacity,
            'equipment': item.get_equipment_display() if hasattr(item, 'get_equipment_display') else '',
            'manager': item.manager.username if item.manager else '',
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
        } for item in queryset.order_by('code')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'meeting_room',
        }

    def handle_meeting_reservation_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import MeetingReservation

        queryset = self._filter_meeting_reservation_queryset(MeetingReservation.objects.all(), user)
        queryset = self._apply_meeting_reservation_filters(queryset, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'meeting_reservation',
            'status': entities.get('status'),
        }

    def handle_meeting_reservation_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import MeetingReservation

        queryset = self._filter_meeting_reservation_queryset(
            MeetingReservation.objects.select_related('meeting_room', 'organizer'),
            user,
        )
        queryset = self._apply_meeting_reservation_filters(queryset, entities)
        items = [{
            'id': item.id,
            'title': item.title,
            'meeting_room': item.meeting_room.name if item.meeting_room else '',
            'organizer': item.organizer.username if item.organizer else '',
            'start_time': item.start_time.strftime('%Y-%m-%d %H:%M') if item.start_time else '',
            'end_time': item.end_time.strftime('%Y-%m-%d %H:%M') if item.end_time else '',
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
        } for item in queryset.order_by('-start_time')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'meeting_reservation',
            'status': entities.get('status'),
        }

    def handle_meeting_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.oa.models import MeetingRecord
        queryset = self._filter_meeting_queryset(MeetingRecord.objects.all(), user)
        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(meeting_date__range=(start_at, end_at))
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'meeting',
        }

    def handle_meeting_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.oa.models import MeetingRecord
        queryset = self._filter_meeting_queryset(
            MeetingRecord.objects.select_related('host', 'recorder', 'room'),
            user,
        )
        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(meeting_date__range=(start_at, end_at))
        items = [{
            'id': item.id,
            'title': item.title,
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
            'host': item.host.username if item.host else '',
        } for item in queryset.order_by('-meeting_date')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'meeting',
        }

    def handle_meeting_minutes_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import MeetingMinutes

        queryset = self._filter_meeting_minutes_queryset(
            MeetingMinutes.objects.select_related('recorder', 'user'),
            user,
            entities,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'meeting_minutes',
        }

    def handle_meeting_minutes_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import MeetingMinutes

        queryset = self._filter_meeting_minutes_queryset(
            MeetingMinutes.objects.select_related('recorder', 'user'),
            user,
            entities,
        )
        items = [{
            'id': item.id,
            'title': item.title,
            'meeting_type': item.meeting_type_display if hasattr(item, 'meeting_type_display') else item.meeting_type,
            'meeting_date': item.meeting_date.strftime('%Y-%m-%d %H:%M') if item.meeting_date else '',
            'recorder': item.recorder.username if item.recorder else '',
            'is_public': item.is_public,
        } for item in queryset.order_by('-meeting_date', '-id')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'meeting_minutes',
        }

    def handle_schedule_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.oa.models import Schedule

        queryset = self._filter_schedule_queryset(
            Schedule.objects.filter(delete_time=0),
            user,
        )
        queryset = self._apply_schedule_filters(queryset, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'schedule',
        }

    def handle_schedule_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.oa.models import Schedule

        queryset = self._filter_schedule_queryset(
            Schedule.objects.filter(delete_time=0),
            user,
        )
        queryset = self._apply_schedule_filters(queryset, entities)
        ordered_items = list(queryset.order_by('-start_time')[self._page_slice(entities)])

        admin_ids = {item.admin_id for item in ordered_items}
        user_model = get_user_model()
        admin_map = {
            admin.id: admin for admin in user_model.objects.filter(id__in=admin_ids)
        } if admin_ids else {}
        items = []
        for item in ordered_items:
            admin = admin_map.get(item.admin_id)
            items.append({
                'id': item.id,
                'title': item.title,
                'start_time': item.start_time.strftime('%Y-%m-%d %H:%M') if item.start_time else '',
                'end_time': item.end_time.strftime('%Y-%m-%d %H:%M') if item.end_time else '',
                'labor_time': item.labor_time,
                'labor_type': '案头工作' if item.labor_type == 1 else '外勤工作',
                'admin_name': getattr(admin, 'username', '') if admin else '',
            })
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'schedule',
        }

    def _filter_meeting_reservation_queryset(self, queryset, user):
        if getattr(user, 'is_superuser', False):
            return queryset
        return queryset.filter(organizer=user)


    def _filter_meeting_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset
        return queryset.filter(
            Q(host=user) |
            Q(recorder=user) |
            Q(participants=user) |
            Q(attendees=user) |
            Q(shared_users=user)
        ).distinct()

    def _filter_meeting_minutes_queryset(self, queryset, user, entities):
        from django.db.models import Q

        if not getattr(user, 'is_superuser', False):
            if entities.get('scope') == 'owned_by_me':
                queryset = queryset.filter(Q(user=user) | Q(recorder=user))
            else:
                queryset = queryset.filter(Q(user=user) | Q(recorder=user) | Q(is_public=True))

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(meeting_date__range=(start_at, end_at))
        return queryset.distinct()

    def _filter_schedule_queryset(self, queryset, user):
        if getattr(user, 'is_superuser', False):
            return queryset
        from apps.customer.crm.permissions import authorized_department_ids

        visibility = Q(admin_id=getattr(user, 'id', None))
        department_ids = authorized_department_ids(user)
        if department_ids:
            visibility |= Q(did__in=department_ids)
        return queryset.filter(visibility)

