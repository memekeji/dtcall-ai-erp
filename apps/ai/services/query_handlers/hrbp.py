# -*- coding: utf-8 -*-
"""hrbp 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class HrbpMixin:
    def handle_enterprise_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.enterprise.models import Enterprise
        count = Enterprise.objects.filter(status=1).count()
        return {
            "type": "count",
            "value": count,
            "data_type": "enterprise"
        }

    def handle_enterprise_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.enterprise.models import Enterprise
        queryset = Enterprise.objects.filter(status=1).order_by("-create_time")
        items = [{
            "id": e.id,
            "name": e.title,
            "city": e.city or "",
            "bank": e.bank or "",
            "status": "启用" if e.status == 1 else "禁用"
        } for e in queryset[self._page_slice(entities)]]
        return {
            "type": "list",
            "items": items,
            "total": queryset.count(),
            "data_type": "enterprise"
        }

    def handle_position_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.user.models.position import Position
        from apps.user.department_scope import visible_department_ids
        queryset = Position.objects.filter(status=1)
        department_ids = visible_department_ids(user)
        if department_ids is not None:
            queryset = queryset.filter(did__in=department_ids)
        count = queryset.count()
        return {
            "type": "count",
            "value": count,
            "data_type": "position"
        }

    def handle_position_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.user.models.position import Position
        from apps.user.department_scope import visible_department_ids
        queryset = Position.objects.filter(status=1)
        department_ids = visible_department_ids(user)
        if department_ids is not None:
            queryset = queryset.filter(did__in=department_ids)
        queryset = queryset.order_by("sort")
        items = [{
            "id": p.id,
            "name": p.title,
            "description": p.desc or "",
            "status": "启用" if p.status == 1 else "禁用"
        } for p in queryset[self._page_slice(entities)]]
        return {
            "type": "list",
            "items": items,
            "total": queryset.count(),
            "data_type": "position"
        }

    def handle_personal_task_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import PersonalTask
        queryset = PersonalTask.objects.filter(user=user)
        queryset = self._apply_personal_task_filters(queryset, entities)
        return {
            "type": "count",
            "value": queryset.count(),
            "data_type": "personal_task"
        }

    def handle_personal_task_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import PersonalTask
        queryset = PersonalTask.objects.filter(user=user)
        queryset = self._apply_personal_task_filters(queryset, entities)
        items = [{
            "id": t.id,
            "title": t.title,
            "status": t.status_display if hasattr(t, "status_display") else t.status,
            "priority": t.priority_display if hasattr(t, "priority_display") else t.priority,
            "due_date": t.due_date.strftime("%Y-%m-%d") if t.due_date else "",
        } for t in queryset.order_by("-priority", "due_date")[self._page_slice(entities)]]
        return {
            "type": "list",
            "items": items,
            "total": queryset.count(),
            "data_type": "personal_task"
        }

    def handle_personal_note_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import PersonalNote
        queryset = PersonalNote.objects.filter(user=user)
        queryset = self._apply_personal_note_filters(queryset, entities)
        return {
            "type": "count",
            "value": queryset.count(),
            "data_type": "personal_note"
        }

    def handle_personal_note_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import PersonalNote
        queryset = PersonalNote.objects.filter(user=user)
        queryset = self._apply_personal_note_filters(queryset, entities)
        items = [{
            "id": n.id,
            "title": n.title,
            "category": n.category_display if hasattr(n, "category_display") else n.category,
            "is_important": n.is_important,
        } for n in queryset.order_by("-updated_at")[self._page_slice(entities)]]
        return {
            "type": "list",
            "items": items,
            "total": queryset.count(),
            "data_type": "personal_note"
        }

    def handle_personal_contact_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import PersonalContact
        queryset = PersonalContact.objects.filter(user=user)
        return {
            "type": "count",
            "value": queryset.count(),
            "data_type": "personal_contact"
        }

    def handle_personal_contact_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.personal.models import PersonalContact
        queryset = PersonalContact.objects.filter(user=user).order_by("name")[self._page_slice(entities)]
        items = [{
            "id": c.id,
            "name": c.name,
            "company": c.company or "",
            "phone": c.phone or c.mobile or "",
            "is_important": c.is_important,
        } for c in queryset]
        return {
            "type": "list",
            "items": items,
            "total": PersonalContact.objects.filter(user=user).count(),
            "data_type": "personal_contact"
        }



    def _extract_employee_entities(self, query_lower, entities):
        if '离职' in query_lower:
            entities['status'] = 'inactive'
        elif any(keyword in query_lower for keyword in ['禁用', '停用', '禁止登录']):
            entities['status'] = 'disabled'
        elif any(keyword in query_lower for keyword in ['待入职', '未入职']):
            entities['status'] = 'pending'
        elif any(keyword in query_lower for keyword in ['在职', '正常员工', '启用员工']):
            entities['status'] = 'active'

    def _extract_reward_punishment_entities(self, query_lower, entities):
        self._extract_time_range_entities(query_lower, entities)
        if any(keyword in query_lower for keyword in ['奖励', '表彰', '嘉奖']):
            entities['type'] = 'reward'
        elif any(keyword in query_lower for keyword in ['处罚', '惩罚', '处分']):
            entities['type'] = 'punishment'

    def _extract_employee_care_entities(self, query_lower, entities):
        self._extract_time_range_entities(query_lower, entities)
        care_type_mapping = {
            'birthday': ['生日关怀', '生日'],
            'holiday': ['节日关怀', '节日'],
            'illness': ['生病慰问', '病假慰问', '住院慰问'],
            'family': ['家庭关怀', '家属关怀'],
            'achievement': ['成就祝贺', '获奖祝贺', '晋升祝贺'],
        }
        for care_type, keywords in care_type_mapping.items():
            if any(keyword in query_lower for keyword in keywords):
                entities['care_type'] = care_type
                break

    def _apply_work_record_filters(self, queryset, entities):
        work_type = entities.get('work_type')
        if work_type:
            queryset = queryset.filter(work_type=work_type)

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(work_date__range=(start_at.date(), (end_at - timedelta(seconds=1)).date()))
        return queryset

    def _apply_work_report_filters(self, queryset, entities):
        report_type = entities.get('report_type')
        if report_type:
            queryset = queryset.filter(report_type=report_type)

        if 'is_submitted' in entities:
            queryset = queryset.filter(is_submitted=entities['is_submitted'])
        return queryset

    def _apply_personal_task_filters(self, queryset, entities):
        status = entities.get('status')
        if status:
            queryset = queryset.filter(status=status)
        return queryset

    def _apply_personal_note_filters(self, queryset, entities):
        if 'is_important' in entities:
            queryset = queryset.filter(is_important=entities['is_important'])
        return queryset

    def handle_employee_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理员工数量查询"""
        from apps.user.models import Admin
        from apps.user.department_scope import filter_employees_by_department
        queryset = self._apply_employee_filters(filter_employees_by_department(Admin.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'employee'
        }

    def handle_employee_count_active(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理在职员工数量查询"""
        from apps.user.models import Admin
        # 在职员工是status=1
        from apps.user.department_scope import filter_employees_by_department
        count = filter_employees_by_department(Admin.objects.filter(status=1), user).count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'employee',
            'status': '在职'
        }

    def handle_employee_count_inactive(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理离职员工数量查询"""
        from apps.user.models import Admin
        # 离职员工是status=2
        from apps.user.department_scope import filter_employees_by_department
        count = filter_employees_by_department(Admin.objects.filter(status=2), user).count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'employee',
            'status': '离职'
        }

    def handle_employee_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理员工列表查询"""
        from apps.user.models import Admin
        from apps.user.department_scope import filter_employees_by_department
        queryset = self._apply_employee_filters(filter_employees_by_department(Admin.objects.all(), user), entities)
        employees = queryset[self._page_slice(entities)]
        employee_list = [{
            'id': employee.id,
            'name': employee.name,
            'department': employee.did,  # 部门ID
            'position': employee.position_name,
            'status': '在职' if employee.status == 1 else '离职' if employee.status == 2 else '其他'
        } for employee in employees]
        return {
            'type': 'list',
            'items': employee_list,
            'total': queryset.count(),
            'data_type': 'employee'
        }

    # 部门相关处理函数
    def handle_department_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理部门数量查询"""
        from apps.department.models import Department
        from apps.user.department_scope import filter_departments_by_scope
        queryset = self._apply_department_filters(filter_departments_by_scope(Department.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'department'
        }

    def handle_department_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        """处理部门列表查询"""
        from apps.department.models import Department
        from apps.user.department_scope import filter_departments_by_scope
        queryset = self._apply_department_filters(filter_departments_by_scope(Department.objects.all(), user), entities)
        departments = queryset[self._page_slice(entities)]
        department_list = [{
            'id': department.id,
            'name': department.name,
            'parent': department.pid  # 上级部门ID
        } for department in departments]
        return {
            'type': 'list',
            'items': department_list,
            'total': queryset.count(),
            'data_type': 'department'
        }

    # 财务相关处理函数
    def handle_reward_punishment_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.user.models.employee import RewardPunishment

        queryset = self._apply_reward_punishment_filters(
            self._scope_employee_record_queryset(
                RewardPunishment.objects.select_related('employee', 'executor').all(), user),
            entities,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'reward_punishment',
            'status': entities.get('type'),
        }

    def handle_reward_punishment_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.user.models.employee import RewardPunishment

        queryset = self._apply_reward_punishment_filters(
            self._scope_employee_record_queryset(
                RewardPunishment.objects.select_related('employee', 'executor').all(), user),
            entities,
        )
        items = [{
            'id': item.id,
            'title': item.title,
            'type': item.get_type_display() if hasattr(item, 'get_type_display') else item.type,
            'level': item.get_level_display() if hasattr(item, 'get_level_display') else item.level,
            'employee': getattr(item.employee, 'username', ''),
            'executor': getattr(item.executor, 'username', ''),
            'effective_date': item.effective_date.strftime('%Y-%m-%d') if item.effective_date else '',
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'reward_punishment',
            'status': entities.get('type'),
        }

    def handle_employee_care_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.user.models.employee import EmployeeCare

        queryset = self._apply_employee_care_filters(
            self._scope_employee_record_queryset(
                EmployeeCare.objects.select_related('employee', 'executor').all(), user),
            entities,
        )
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'employee_care',
            'status': entities.get('care_type'),
        }

    def handle_employee_care_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.user.models.employee import EmployeeCare

        queryset = self._apply_employee_care_filters(
            self._scope_employee_record_queryset(
                EmployeeCare.objects.select_related('employee', 'executor').all(), user),
            entities,
        )
        items = [{
            'id': item.id,
            'title': item.title,
            'care_type': item.get_care_type_display() if hasattr(item, 'get_care_type_display') else item.care_type,
            'employee': getattr(item.employee, 'username', ''),
            'executor': getattr(item.executor, 'username', ''),
            'care_date': item.care_date.strftime('%Y-%m-%d') if item.care_date else '',
        } for item in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'employee_care',
            'status': entities.get('care_type'),
        }

