# -*- coding: utf-8 -*-
"""misc 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class MiscMixin:
    def handle_vehicle_oil_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import VehicleOil

        queryset = self._scope_office_queryset(VehicleOil.objects.all(), user)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'vehicle_oil'
        }

    def handle_vehicle_oil_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import VehicleOil

        queryset = self._scope_office_queryset(
            VehicleOil.objects.select_related('vehicle', 'operator'), user)
        items = [{
            'id': item.id,
            'license_plate': item.vehicle.license_plate if item.vehicle else '',
            'oil_amount': item.oil_amount,
            'oil_cost': item.oil_cost,
            'mileage': item.mileage,
            'oil_date': item.oil_date.strftime('%Y-%m-%d') if item.oil_date else '',
            'gas_station': item.gas_station,
            'operator': item.operator.username if item.operator else '',
        } for item in queryset.order_by('-oil_date')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'vehicle_oil'
        }

    def _get_user_department_id(self, user):
        dept_id = getattr(user, 'did', None)
        if dept_id:
            return dept_id
        employee = getattr(user, 'employee', None)
        return getattr(employee, 'department_id', None)

    def _apply_notice_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'published':
            queryset = queryset.filter(is_published=True)
        elif status == 'draft':
            queryset = queryset.filter(is_published=False)
        elif status == 'top':
            queryset = queryset.filter(is_top=True)

        notice_type = entities.get('notice_type')
        if notice_type in {'company', 'system', 'urgent'}:
            queryset = queryset.filter(notice_type=notice_type)

        keyword = entities.get('keyword') or entities.get('keywords')
        if keyword:
            queryset = queryset.filter(
                models.Q(title__icontains=keyword) |
                models.Q(content__icontains=keyword)
            )

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(created_at__range=(start_at, end_at))
        return queryset

    def _apply_production_plan_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'pending':
            queryset = queryset.filter(status=1)
        elif status == 'approved':
            queryset = queryset.filter(status=2)
        elif status == 'in_progress':
            queryset = queryset.filter(status=3)
        elif status == 'completed':
            queryset = queryset.filter(status=4)
        elif status == 'cancelled':
            queryset = queryset.filter(status=5)
        elif status == 'paused':
            queryset = queryset.filter(status=6)

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(plan_start_date__range=(start_at.date(), end_at.date()))
        return queryset

    def _apply_production_task_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'pending':
            queryset = queryset.filter(status=1)
        elif status == 'in_progress':
            queryset = queryset.filter(status=2)
        elif status == 'completed':
            queryset = queryset.filter(status=3)
        elif status == 'paused':
            queryset = queryset.filter(status=4)
        elif status == 'cancelled':
            queryset = queryset.filter(status=5)
        elif status == 'unfinished':
            queryset = queryset.filter(status__in=[1, 2, 4, 6])

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(plan_start_time__range=(start_at, end_at))
        return queryset

    def _apply_production_equipment_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'normal':
            queryset = queryset.filter(status=1)
        elif status == 'maintenance':
            queryset = queryset.filter(status=2)
        elif status == 'disabled':
            queryset = queryset.filter(status=3)
        elif status == 'scrapped':
            queryset = queryset.filter(status=4)
        return queryset

    def _apply_active_status_filter(self, queryset, entities, field_name):
        status = entities.get('status')
        if status == 'active':
            return queryset.filter(**{field_name: True})
        if status == 'inactive':
            return queryset.filter(**{field_name: False})
        return queryset

    def _apply_employee_filters(self, queryset, entities):
        status = entities.get('status')
        status_mapping = {
            'pending': -1,
            'disabled': 0,
            'active': 1,
            'inactive': 2,
        }
        mapped_status = status_mapping.get(status, status if isinstance(status, int) else None)
        if mapped_status is not None:
            queryset = queryset.filter(status=mapped_status)
        return queryset

    def _apply_reward_punishment_filters(self, queryset, entities):
        record_type = entities.get('type')
        if record_type in {'reward', 'punishment'}:
            queryset = queryset.filter(type=record_type)
        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(
                    effective_date__range=(start_at.date(), (end_at - timedelta(seconds=1)).date())
                )
        return queryset

    def _apply_employee_care_filters(self, queryset, entities):
        care_type = entities.get('care_type')
        if care_type:
            queryset = queryset.filter(care_type=care_type)
        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(
                    care_date__range=(start_at.date(), (end_at - timedelta(seconds=1)).date())
                )
        return queryset

    def _apply_process_filters(self, queryset, entities):
        status_mapping = {
            'pending': 1,
            'approved': 2,
            'in_progress': 3,
            'completed': 4,
            'cancelled': 5,
        }
        status = entities.get('status')
        mapped_status = status_mapping.get(status, status if isinstance(status, int) else None)
        if mapped_status is not None:
            queryset = queryset.filter(status=mapped_status)
        return queryset

    def _apply_quality_check_filters(self, queryset, entities):
        status = entities.get('status')
        status_mapping = {
            'qualified': 1,
            'unqualified': 2,
            'pending': 3,
        }
        mapped_status = status_mapping.get(status, status if isinstance(status, int) else None)
        if mapped_status is not None:
            queryset = queryset.filter(result=mapped_status)
        return self._apply_datetime_range_filter(queryset, entities, 'check_time')

    def _apply_datacollection_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'normal':
            queryset = queryset.filter(is_normal=True)
        elif status == 'abnormal':
            queryset = queryset.filter(is_normal=False)
        return self._apply_datetime_range_filter(queryset, entities, 'collect_time')

    def _apply_department_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'active':
            queryset = queryset.filter(status=1)
        elif status == 'inactive':
            queryset = queryset.filter(status=0)
        department_names = entities.get('department_names') or []
        if department_names:
            name_filter = models.Q()
            for name in department_names:
                name_filter |= models.Q(name__icontains=name)
            queryset = queryset.filter(name_filter)
        return queryset

    def _apply_office_status_filters(self, queryset, entities, allowed_statuses):
        status = entities.get('status')
        if status in allowed_statuses:
            queryset = queryset.filter(status=status)
        return queryset

    def _apply_asset_repair_filters(self, queryset, entities):
        status = entities.get('status')
        if status in {'pending', 'processing', 'completed', 'cancelled'}:
            queryset = queryset.filter(status=status)
        return queryset

    def _apply_vehicle_maintenance_filters(self, queryset, entities):
        maintenance_type = entities.get('maintenance_type')
        if maintenance_type in {'repair', 'maintain'}:
            queryset = queryset.filter(maintenance_type=maintenance_type)
        return queryset

    def _apply_vehicle_fee_filters(self, queryset, entities):
        fee_type = entities.get('fee_type')
        if fee_type in {'fuel', 'insurance', 'tax', 'parking', 'toll', 'fine', 'other'}:
            queryset = queryset.filter(fee_type=fee_type)
        return queryset

    def _apply_meeting_room_filters(self, queryset, entities):
        status = entities.get('status')
        if status in {'active', 'inactive', 'pending', 'deleted'}:
            queryset = queryset.filter(status=status)
        for field_name in ['has_projector', 'has_whiteboard', 'has_tv', 'has_phone', 'has_wifi']:
            if field_name in entities:
                queryset = queryset.filter(**{field_name: bool(entities[field_name])})
        return queryset

    def _apply_meeting_reservation_filters(self, queryset, entities):
        status = entities.get('status')
        if status in {'pending', 'approved', 'rejected', 'cancelled'}:
            queryset = queryset.filter(status=status)

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(start_time__range=(start_at, end_at))
        return queryset

    def _apply_seal_filters(self, queryset, entities):
        queryset = self._apply_active_status_filter(queryset, entities, 'is_active')
        seal_type = entities.get('seal_type')
        if seal_type:
            queryset = queryset.filter(seal_type=seal_type)
        return queryset

    def _apply_seal_application_filters(self, queryset, entities):
        status = entities.get('status')
        if status in {'pending', 'approved', 'rejected', 'used', 'cancelled'}:
            queryset = queryset.filter(status=status)
        return queryset

    def _apply_finance_expense_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'pending_payment':
            queryset = queryset.filter(pay_status=0)
        elif status == 'paid':
            queryset = queryset.filter(pay_status=1)

        check_status = entities.get('check_status')
        check_status_mapping = {
            'pending': 0,
            'reviewing': 1,
            'approved': 2,
            'rejected': 3,
            'cancelled': 4,
        }
        mapped_check_status = check_status_mapping.get(check_status, check_status if isinstance(check_status, int) else None)
        if mapped_check_status is not None:
            queryset = queryset.filter(check_status=mapped_check_status)

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(
                    create_time__gte=int(start_at.timestamp()),
                    create_time__lt=int(end_at.timestamp()),
                )
        return queryset

    def _apply_finance_invoice_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'unissued':
            queryset = queryset.filter(open_status=0)
        elif status == 'issued':
            queryset = queryset.filter(open_status=1)
        elif status == 'void':
            queryset = queryset.filter(open_status=2)

        enter_status = entities.get('enter_status')
        enter_status_mapping = {
            'none': 0,
            'partial': 1,
            'full': 2,
        }
        mapped_enter_status = enter_status_mapping.get(enter_status, enter_status if isinstance(enter_status, int) else None)
        if mapped_enter_status is not None:
            queryset = queryset.filter(enter_status=mapped_enter_status)

        check_status = entities.get('check_status')
        check_status_mapping = {
            'pending': 0,
            'reviewing': 1,
            'approved': 2,
            'rejected': 3,
            'cancelled': 4,
        }
        mapped_check_status = check_status_mapping.get(check_status, check_status if isinstance(check_status, int) else None)
        if mapped_check_status is not None:
            queryset = queryset.filter(check_status=mapped_check_status)
        return queryset

    def _apply_advanced_finance_filters(self, queryset, entities, data_type):
        status = entities.get('status')
        status_mappings = {
            'finance_account': {'inactive': 'disabled'},
            'finance_budget': {'active': 'active', 'draft': 'draft', 'closed': 'closed'},
            'finance_receivable': {
                'pending': 'pending',
                'partial': 'partial',
                'settled': 'settled',
                'overdue': 'overdue',
                'bad_debt': 'bad_debt',
            },
            'finance_payable': {
                'pending': 'pending',
                'partial': 'partial',
                'settled': 'settled',
                'overdue': 'overdue',
            },
        }
        mapped_status = status_mappings.get(data_type, {}).get(status, status)
        if data_type in status_mappings and mapped_status:
            queryset = queryset.filter(status=mapped_status)

        if data_type == 'finance_bank_transaction':
            direction = entities.get('direction')
            if direction in {'in', 'out'}:
                queryset = queryset.filter(direction=direction)
            match_status = entities.get('match_status')
            if match_status in {'matched', 'unmatched'}:
                queryset = queryset.filter(match_status=match_status)
            queryset = self._apply_datetime_range_filter(queryset, entities, 'transaction_date')
        return queryset

    def _build_advanced_finance_count(self, queryset, data_type, entities):
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': data_type,
            'status': entities.get('status'),
        }

    def _build_advanced_finance_list(self, queryset, data_type, entities):
        fields = {
            'finance_account': ['id', 'name', 'account_type', 'bank_name', 'account_no', 'currency', 'current_balance', 'status'],
            'finance_budget': ['id', 'name', 'period_type', 'budget_amount', 'used_amount', 'status', 'start_date', 'end_date'],
            'finance_receivable': ['id', 'code', 'amount', 'received_amount', 'due_date', 'status'],
            'finance_payable': ['id', 'code', 'amount', 'paid_amount', 'due_date', 'status'],
            'finance_bank_transaction': ['id', 'transaction_no', 'transaction_date', 'direction', 'amount', 'counterparty', 'purpose', 'match_status'],
        }
        items = []
        for item in queryset[self._page_slice(entities)]:
            row = {field: getattr(item, field, '') for field in fields[data_type]}
            if data_type == 'finance_bank_transaction':
                row['account'] = getattr(getattr(item, 'account', None), 'name', '')
            for date_field in ['start_date', 'end_date', 'due_date', 'transaction_date']:
                if hasattr(row.get(date_field), 'strftime'):
                    row[date_field] = row[date_field].strftime('%Y-%m-%d')
            items.append(row)
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': data_type,
            'status': entities.get('status'),
        }

    def _apply_ai_center_filters(self, queryset, entities, data_type):
        status = entities.get('status')
        if status:
            queryset = queryset.filter(status=status)
        if data_type == 'ai_model_config':
            if 'is_active' in entities:
                queryset = queryset.filter(is_active=entities['is_active'])
            if 'is_default' in entities:
                queryset = queryset.filter(is_default=entities['is_default'])
        return self._apply_datetime_range_filter(queryset, entities, 'created_at')

    def _build_ai_center_count(self, queryset, data_type, entities):
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': data_type,
            'status': entities.get('status'),
        }

    def _build_ai_center_list(self, queryset, data_type, entities):
        fields = {
            'ai_model_config': ['id', 'name', 'is_default', 'is_active'],
            'ai_knowledge_base': ['id', 'name', 'description', 'status'],
            'ai_task': ['id', 'task_type', 'status', 'error_message'],
            'ai_workflow': ['id', 'name', 'description', 'status', 'is_public'],
        }
        items = []
        for item in queryset[self._page_slice(entities)]:
            row = {field: getattr(item, field, '') for field in fields[data_type]}
            if data_type == 'ai_model_config':
                row['provider'] = item.provider
                row['primary_model'] = item.primary_model_name()
            elif data_type == 'ai_knowledge_base':
                row['creator'] = getattr(getattr(item, 'creator', None), 'username', '')
            elif data_type == 'ai_task':
                row['user'] = getattr(getattr(item, 'user', None), 'username', '')
            elif data_type == 'ai_workflow':
                row['owner'] = getattr(getattr(item, 'owner', None), 'username', '')
            items.append(row)
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': data_type,
            'status': entities.get('status'),
        }

    def _apply_supply_chain_filters(self, queryset, entities, data_type):
        status = entities.get('status')
        if status:
            queryset = queryset.filter(status=status)
        if 'is_abnormal' in entities and data_type == 'supply_chain_pr_review':
            queryset = queryset.filter(is_abnormal=entities['is_abnormal'])
        return self._apply_datetime_range_filter(queryset, entities, 'create_time')

    def _build_supply_chain_count(self, queryset, data_type, entities):
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': data_type,
            'status': entities.get('status'),
        }

    def _build_supply_chain_list(self, queryset, data_type, entities):
        fields = {
            'supply_chain_forecast': ['id', 'code', 'name', 'status', 'period_start', 'period_end', 'summary'],
            'supply_chain_outsource': ['id', 'code', 'quantity', 'status'],
            'supply_chain_pr_review': ['id', 'code', 'title', 'source_code', 'status', 'is_abnormal', 'recommended_action'],
            'supply_chain_price_review': ['id', 'code', 'quoted_price', 'status', 'ai_summary'],
            'supply_chain_sample': ['id', 'code', 'material_name', 'specification', 'quantity', 'required_date', 'status'],
        }
        items = []
        for item in queryset[self._page_slice(entities)]:
            row = {field: getattr(item, field, '') for field in fields[data_type]}
            if data_type in {'supply_chain_forecast', 'supply_chain_outsource'}:
                row['product'] = getattr(getattr(item, 'product', None), 'name', '')
            if data_type in {'supply_chain_outsource', 'supply_chain_price_review', 'supply_chain_sample'}:
                row['supplier'] = getattr(getattr(item, 'supplier', None), 'name', '')
            if data_type == 'supply_chain_price_review':
                row['item_name'] = getattr(getattr(item, 'inventory_item', None), 'name', '')
            if data_type == 'supply_chain_sample':
                engineer = getattr(item, 'engineer', None)
                row['engineer'] = getattr(engineer, 'name', '') or getattr(engineer, 'username', '')
            for date_field in ['period_start', 'period_end', 'required_date']:
                if hasattr(row.get(date_field), 'strftime'):
                    row[date_field] = row[date_field].strftime('%Y-%m-%d')
            items.append(row)
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': data_type,
            'status': entities.get('status'),
        }

    def _apply_warehouse_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'active':
            queryset = queryset.filter(status=1)
        elif status == 'inactive':
            queryset = queryset.filter(status=0)

        warehouse_type = entities.get('warehouse_type')
        if warehouse_type:
            queryset = queryset.filter(warehouse_type=warehouse_type)
        return queryset

    def _apply_inventory_filters(self, queryset, entities):
        status = entities.get('status')
        if status in {'normal', 'locked', 'quarantine'}:
            queryset = queryset.filter(status=status)
        return queryset

    def _apply_stock_movement_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'pending':
            queryset = queryset.filter(status=1)
        elif status == 'approved':
            queryset = queryset.filter(status=2)
        elif status == 'stocked':
            queryset = queryset.filter(status=3)
        elif status == 'cancelled':
            queryset = queryset.filter(status=4)

        stock_type = entities.get('stock_type')
        if stock_type:
            if hasattr(queryset.model, 'stock_in_type'):
                queryset = queryset.filter(stock_in_type=stock_type)
            elif hasattr(queryset.model, 'stock_out_type'):
                queryset = queryset.filter(stock_out_type=stock_type)
        return queryset

    def _apply_datetime_range_filter(self, queryset, entities, field_name):
        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                return queryset.filter(**{f'{field_name}__range': (start_at, end_at)})
        return queryset

    def _apply_schedule_filters(self, queryset, entities):
        labor_type = entities.get('labor_type')
        if labor_type:
            queryset = queryset.filter(labor_type=labor_type)

        keyword = entities.get('keyword') or entities.get('keywords')
        if keyword:
            queryset = queryset.filter(
                models.Q(title__icontains=keyword) |
                models.Q(content__icontains=keyword)
            )

        time_range = entities.get('time_range')
        if time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                queryset = queryset.filter(start_time__range=(start_at, end_at))
        return queryset

    def _resolve_time_range(self, time_range):
        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        if time_range == 'today':
            return today_start, today_start + timedelta(days=1)
        if time_range == 'yesterday':
            return today_start - timedelta(days=1), today_start
        if time_range == 'this_week':
            start = today_start - timedelta(days=today_start.weekday())
            return start, start + timedelta(days=7)
        if time_range == 'last_week':
            end = today_start - timedelta(days=today_start.weekday())
            return end - timedelta(days=7), end
        if time_range == 'this_month':
            start = today_start.replace(day=1)
            if start.month == 12:
                end = start.replace(year=start.year + 1, month=1)
            else:
                end = start.replace(month=start.month + 1)
            return start, end
        if time_range == 'last_month':
            current_month_start = today_start.replace(day=1)
            last_month_end = current_month_start
            last_month_start = (current_month_start - timedelta(days=1)).replace(day=1)
            return last_month_start, last_month_end
        if time_range == 'recent':
            return now - timedelta(days=30), now
        return None, None
