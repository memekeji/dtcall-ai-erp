# -*- coding: utf-8 -*-
"""permissions 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class PermissionsMixin:
    def check_permission(self, user: User, intent: str) -> bool:
        """
        检查用户权限
        使用部门-角色-权限三维权限校验逻辑

        Args:
            user: 当前用户
            intent: 查询意图

        Returns:
            bool: 是否有权限
        """
        # 超级管理员拥有所有权限
        if getattr(user, 'is_superuser', False):
            logger.info(f"超级管理员 {user.username} 访问所有权限")
            return True

        # 处理data_query意图，它是一个高层意图，需要进一步处理
        if intent == 'data_query':
            # data_query是高层意图，所有登录用户都可以访问
            # 具体的业务权限会在后续处理中检查
            logger.info(f"用户 {user.username} 访问 data_query 高层意图，允许访问")
            return True

        if intent in {'greeting', 'ai_chat'}:
            return True

        # 1. 基于具体意图的权限检查
        permission = self.permission_mapping.get(intent) or self.specific_intent_permissions.get(intent)
        if not permission:
            data_type = self._get_data_type_from_specific_intent(intent) or intent.split('_')[0]
            permission = self.permission_mapping.get(data_type)

        if permission:
            if permission == '__authenticated__':
                has_access = bool(getattr(user, 'is_authenticated', False))
                logger.info(f"用户 {user.username} 访问 {intent} 登录态检查结果: {has_access}")
                return has_access
            # 2. 使用Django内置权限系统检查
            from apps.ai.services.permission_guard import user_has_permission
            has_perm = user_has_permission(user, permission)
            logger.info(f"用户 {user.username} 访问 {intent} 权限检查结果: {has_perm}")
            return has_perm

        # 3. 未找到权限映射时拒绝访问，避免 AI 查询绕过具体业务权限
        logger.warning(f"用户 {user.username} 访问 {intent} 未找到对应权限映射，拒绝访问")
        return False

    @staticmethod
    def _get_resource_display_name(resource: str) -> str:
        from apps.ai.services.project_mcp_service import ProjectMCPService
        return ProjectMCPService.RESOURCE_METADATA.get(resource, {}).get('label', resource)


    def _scope_finance_queryset(self, queryset, user):
        from apps.finance.access import finance_scope

        return finance_scope(user, queryset)

    def _scope_supply_chain_queryset(self, queryset, user):
        from apps.supply_chain.access import supply_chain_scope

        return supply_chain_scope(user, queryset)

    def _scope_office_queryset(self, queryset, user):
        if not getattr(user, 'is_authenticated', False):
            return queryset.none()
        if getattr(user, 'is_superuser', False):
            return queryset

        from apps.customer.crm.permissions import authorized_department_ids

        fields = {
            value
            for field in queryset.model._meta.concrete_fields
            for value in (field.name, field.attname)
        }
        visibility = Q(pk__in=[])
        for field_name in ('responsible_person_id', 'driver_id', 'reporter_id',
                           'repair_person_id', 'operator_id', 'keeper_id',
                           'applicant_id', 'approver_id'):
            if field_name in fields:
                visibility |= Q(**{field_name: user.pk})
        model_name = queryset.model._meta.model_name
        if model_name == 'assetrepair':
            visibility |= Q(asset__responsible_person_id=user.pk)
        elif model_name in {'vehiclemaintenance', 'vehiclefee', 'vehicleoil'}:
            visibility |= Q(vehicle__driver_id=user.pk)
        elif model_name == 'sealapplication':
            visibility |= Q(seal__keeper_id=user.pk)
        department_ids = authorized_department_ids(user)
        if 'department_id' in fields and department_ids:
            visibility |= Q(department_id__in=department_ids)
        return queryset.filter(visibility).distinct()

    def _scope_inventory_movement_queryset(self, queryset, user, *, include_return_links=True):
        """Limit stock documents through their business owner or operator."""
        if not getattr(user, 'is_authenticated', False):
            return queryset.none()
        if getattr(user, 'is_superuser', False):
            return queryset

        from apps.customer.crm.permissions import customer_scope
        from apps.finance.access import finance_scope
        from apps.inventory.access import warehouse_scope
        from apps.inventory.models import PurchaseOrder, SalesOrder, StockIn, StockOut
        from apps.production.access import production_plan_scope, production_task_scope

        fields = {
            value
            for field in queryset.model._meta.concrete_fields
            for value in (field.name, field.attname)
        }
        visibility = Q(pk__in=[])
        if 'warehouse_id' in fields:
            visibility |= Q(warehouse_id__in=warehouse_scope(user).values('pk'))
        for field_name in ('checker_id', 'stocker_id'):
            if field_name in fields:
                visibility |= Q(**{field_name: user.pk})
        if 'production_plan_id' in fields:
            visibility |= Q(
                production_plan_id__in=production_plan_scope(user).values('pk'))
        if 'production_task_id' in fields:
            visibility |= Q(
                production_task_id__in=production_task_scope(user).values('pk'))
        if 'purchase_order_id' in fields:
            visibility |= Q(
                purchase_order_id__in=finance_scope(
                    user, PurchaseOrder.objects.all()).values('pk'))
        if 'sales_order_id' in fields:
            sales_orders = SalesOrder.objects.filter(
                Q(creator_id=user.pk) |
                Q(customer_id__in=customer_scope(user).values('pk'))
            )
            visibility |= Q(sales_order_id__in=sales_orders.values('pk'))
        if include_return_links:
            if queryset.model is StockIn and 'return_stock_out_id' in fields:
                source = self._scope_inventory_movement_queryset(
                    StockOut.objects.all(), user, include_return_links=False)
                visibility |= Q(return_stock_out_id__in=source.values('pk'))
            elif queryset.model is StockOut and 'return_stock_in_id' in fields:
                source = self._scope_inventory_movement_queryset(
                    StockIn.objects.all(), user, include_return_links=False)
                visibility |= Q(return_stock_in_id__in=source.values('pk'))
        return queryset.filter(visibility).distinct()

    def _scope_employee_record_queryset(self, queryset, user):
        if not getattr(user, 'is_authenticated', False):
            return queryset.none()

        from apps.user.department_scope import filter_employees_by_department
        from apps.user.models import Admin

        visible_employee_ids = filter_employees_by_department(
            Admin.objects.all(), user).values('pk')
        return queryset.filter(employee_id__in=visible_employee_ids)

