# -*- coding: utf-8 -*-
"""documents_assets 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class DocumentsAssetsMixin:
    def _extract_asset_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['维修中', '维修的', '报修']):
            entities['status'] = 'repair'
        elif any(keyword in query_lower for keyword in ['报废', '已废弃']):
            entities['status'] = 'scrap'
        elif any(keyword in query_lower for keyword in ['丢失', '遗失']):
            entities['status'] = 'lost'
        elif any(keyword in query_lower for keyword in ['正常', '可用']):
            entities['status'] = 'normal'

    def _extract_vehicle_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['维修中', '维修的', '检修']):
            entities['status'] = 'repair'
        elif any(keyword in query_lower for keyword in ['报废', '已废弃']):
            entities['status'] = 'scrap'
        elif any(keyword in query_lower for keyword in ['正常', '可用']):
            entities['status'] = 'normal'

    def _extract_asset_repair_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['待处理', '待维修', '未处理']):
            entities['status'] = 'pending'
        elif any(keyword in query_lower for keyword in ['处理中', '维修中']):
            entities['status'] = 'processing'
        elif any(keyword in query_lower for keyword in ['已完成', '已维修', '完成的']):
            entities['status'] = 'completed'
        elif any(keyword in query_lower for keyword in ['已取消', '已撤销', '取消的']):
            entities['status'] = 'cancelled'

    def _extract_vehicle_maintenance_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['保养记录', '车辆保养', '保养的']):
            entities['maintenance_type'] = 'maintain'
        elif any(keyword in query_lower for keyword in ['维修记录', '车辆维修', '维修的']):
            entities['maintenance_type'] = 'repair'

    def _extract_vehicle_fee_entities(self, query_lower, entities):
        fee_type_mapping = {
            '燃油费': 'fuel',
            '油费': 'fuel',
            '保险费': 'insurance',
            '保险': 'insurance',
            '车船税': 'tax',
            '停车费': 'parking',
            '过路费': 'toll',
            '通行费': 'toll',
            '罚款': 'fine',
            '违章': 'fine',
            '其他': 'other',
        }
        for keyword, fee_type in fee_type_mapping.items():
            if keyword in query_lower:
                entities['fee_type'] = fee_type
                break

    def _extract_seal_entities(self, query_lower, entities):
        self._extract_enabled_status_entities(query_lower, entities)
        seal_type_mapping = {
            '公司公章': 'company',
            '公章': 'company',
            '合同专用章': 'contract',
            '合同章': 'contract',
            '财务专用章': 'finance',
            '财务章': 'finance',
            '法人章': 'legal',
        }
        for keyword, seal_type in seal_type_mapping.items():
            if keyword in query_lower:
                entities['seal_type'] = seal_type
                break

    def _extract_seal_application_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['待审核', '待审批', '待处理']):
            entities['status'] = 'pending'
        elif any(keyword in query_lower for keyword in ['已通过', '审核通过', '审批通过']):
            entities['status'] = 'approved'
        elif any(keyword in query_lower for keyword in ['已拒绝', '已驳回', '审核不通过', '审批不通过']):
            entities['status'] = 'rejected'
        elif any(keyword in query_lower for keyword in ['已用章', '已盖章']):
            entities['status'] = 'used'
        elif any(keyword in query_lower for keyword in ['已取消', '已撤销', '已撤回']):
            entities['status'] = 'cancelled'

    def handle_document_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Document

        queryset = self._filter_document_queryset(Document.objects.all(), user)
        queryset = self._apply_document_filters(queryset, entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'document'
        }

    def handle_document_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Document

        queryset = self._filter_document_queryset(
            Document.objects.select_related('author', 'category', 'department', 'current_reviewer').prefetch_related('target_users', 'target_departments'),
            user,
        )
        queryset = self._apply_document_filters(queryset, entities)
        items = [{
            'id': item.id,
            'title': item.title,
            'document_number': item.document_number,
            'category': item.category.name if item.category else '',
            'author': item.author.username if item.author else '',
            'department': item.department.name if item.department else '',
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
            'urgency': item.get_urgency_display() if hasattr(item, 'get_urgency_display') else item.urgency,
            'publish_time': item.publish_time.strftime('%Y-%m-%d %H:%M') if item.publish_time else '',
        } for item in queryset.order_by('-created_at')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'document'
        }

    def handle_document_category_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import DocumentCategory

        queryset = self._apply_active_status_filter(DocumentCategory.objects.all(), entities, 'is_active')
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'document_category'
        }

    def handle_document_category_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import DocumentCategory

        queryset = self._apply_active_status_filter(DocumentCategory.objects.all(), entities, 'is_active')
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'description': item.description or '',
            'is_active': item.is_active,
            'status': '启用' if item.is_active else '停用',
        } for item in queryset.order_by('code')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'document_category'
        }

    def handle_asset_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Asset

        queryset = self._apply_office_status_filters(
            self._scope_office_queryset(Asset.objects.all(), user),
            entities, {'normal', 'repair', 'scrap', 'lost'})
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'asset'
        }

    def handle_asset_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Asset

        queryset = self._apply_office_status_filters(
            self._scope_office_queryset(
                Asset.objects.select_related('category', 'brand', 'responsible_person', 'department'),
                user),
            entities,
            {'normal', 'repair', 'scrap', 'lost'},
        )
        items = [{
            'id': item.id,
            'asset_number': item.asset_number,
            'name': item.name,
            'category': item.category.name if item.category else '',
            'brand': item.brand.name if item.brand else '',
            'model': item.model or '',
            'location': item.location or '',
            'responsible_person': item.responsible_person.username if item.responsible_person else '',
            'department': item.department.name if item.department else '',
            'purchase_price': item.purchase_price,
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
        } for item in queryset.order_by('-created_at')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'asset'
        }

    def handle_asset_category_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import AssetCategory

        queryset = self._apply_active_status_filter(AssetCategory.objects.all(), entities, 'is_active')
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'asset_category'
        }

    def handle_asset_category_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import AssetCategory

        queryset = self._apply_active_status_filter(
            AssetCategory.objects.select_related('parent'),
            entities,
            'is_active',
        )
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'parent': item.parent.name if item.parent else '',
            'description': item.description or '',
            'sort_order': item.sort_order,
            'is_active': item.is_active,
            'status': '启用' if item.is_active else '停用',
        } for item in queryset.order_by('sort_order', 'name')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'asset_category'
        }

    def handle_asset_brand_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import AssetBrand

        queryset = self._apply_active_status_filter(AssetBrand.objects.all(), entities, 'is_active')
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'asset_brand'
        }

    def handle_asset_brand_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import AssetBrand

        queryset = self._apply_active_status_filter(AssetBrand.objects.all(), entities, 'is_active')
        items = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'description': item.description or '',
            'is_active': item.is_active,
            'status': '启用' if item.is_active else '停用',
        } for item in queryset.order_by('name')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'asset_brand'
        }

    def handle_vehicle_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Vehicle

        queryset = self._apply_office_status_filters(
            self._scope_office_queryset(Vehicle.objects.all(), user),
            entities, {'normal', 'repair', 'scrap'})
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'vehicle'
        }

    def handle_vehicle_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Vehicle

        queryset = self._apply_office_status_filters(
            self._scope_office_queryset(Vehicle.objects.select_related('driver'), user),
            entities,
            {'normal', 'repair', 'scrap'},
        )
        items = [{
            'id': item.id,
            'license_plate': item.license_plate,
            'brand': item.brand,
            'model': item.model,
            'color': item.color,
            'driver': item.driver.username if item.driver else '',
            'purchase_price': item.purchase_price,
            'insurance_expire': item.insurance_expire.strftime('%Y-%m-%d') if item.insurance_expire else '',
            'annual_inspection': item.annual_inspection.strftime('%Y-%m-%d') if item.annual_inspection else '',
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
        } for item in queryset.order_by('-created_at')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'vehicle'
        }

    def handle_asset_repair_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import AssetRepair

        queryset = self._apply_asset_repair_filters(
            self._scope_office_queryset(AssetRepair.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'asset_repair'
        }

    def handle_asset_repair_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import AssetRepair

        queryset = self._apply_asset_repair_filters(
            self._scope_office_queryset(
                AssetRepair.objects.select_related('asset', 'reporter', 'repair_person'), user),
            entities,
        )
        items = [{
            'id': item.id,
            'asset_name': item.asset.name if item.asset else '',
            'asset_number': item.asset.asset_number if item.asset else '',
            'reporter': item.reporter.username if item.reporter else '',
            'repair_person': item.repair_person.username if item.repair_person else '',
            'fault_description': item.fault_description,
            'repair_description': item.repair_description,
            'repair_cost': item.repair_cost,
            'report_time': item.report_time.strftime('%Y-%m-%d %H:%M') if item.report_time else '',
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
        } for item in queryset.order_by('-report_time')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'asset_repair'
        }

    def handle_vehicle_maintenance_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import VehicleMaintenance

        queryset = self._apply_vehicle_maintenance_filters(
            self._scope_office_queryset(VehicleMaintenance.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'vehicle_maintenance'
        }

    def handle_vehicle_maintenance_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import VehicleMaintenance

        queryset = self._apply_vehicle_maintenance_filters(
            self._scope_office_queryset(
                VehicleMaintenance.objects.select_related('vehicle', 'operator'), user),
            entities,
        )
        items = [{
            'id': item.id,
            'license_plate': item.vehicle.license_plate if item.vehicle else '',
            'maintenance_type': item.get_maintenance_type_display() if hasattr(item, 'get_maintenance_type_display') else item.maintenance_type,
            'maintenance_date': item.maintenance_date.strftime('%Y-%m-%d') if item.maintenance_date else '',
            'mileage': item.mileage,
            'cost': item.cost,
            'service_provider': item.service_provider,
            'description': item.description,
            'operator': item.operator.username if item.operator else '',
        } for item in queryset.order_by('-maintenance_date')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'vehicle_maintenance'
        }

    def handle_vehicle_fee_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import VehicleFee

        queryset = self._apply_vehicle_fee_filters(
            self._scope_office_queryset(VehicleFee.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'vehicle_fee'
        }

    def handle_vehicle_fee_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import VehicleFee

        queryset = self._apply_vehicle_fee_filters(
            self._scope_office_queryset(
                VehicleFee.objects.select_related('vehicle', 'operator'), user),
            entities,
        )
        items = [{
            'id': item.id,
            'license_plate': item.vehicle.license_plate if item.vehicle else '',
            'fee_type': item.get_fee_type_display() if hasattr(item, 'get_fee_type_display') else item.fee_type,
            'amount': item.amount,
            'fee_date': item.fee_date.strftime('%Y-%m-%d') if item.fee_date else '',
            'description': item.description,
            'operator': item.operator.username if item.operator else '',
        } for item in queryset.order_by('-fee_date')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'vehicle_fee'
        }

    def handle_seal_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Seal

        queryset = self._apply_seal_filters(
            self._scope_office_queryset(Seal.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'seal'
        }

    def handle_seal_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import Seal

        queryset = self._apply_seal_filters(
            self._scope_office_queryset(Seal.objects.select_related('keeper'), user), entities)
        items = [{
            'id': item.id,
            'name': item.name,
            'seal_type': item.get_seal_type_display() if hasattr(item, 'get_seal_type_display') else item.seal_type,
            'keeper': item.keeper.username if item.keeper else '',
            'location': item.location or '',
            'is_active': item.is_active,
            'status': '启用' if item.is_active else '停用',
        } for item in queryset.order_by('name')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'seal'
        }

    def handle_seal_application_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import SealApplication

        queryset = self._apply_seal_application_filters(
            self._scope_office_queryset(SealApplication.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'seal_application'
        }

    def handle_seal_application_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.system.models import SealApplication

        queryset = self._apply_seal_application_filters(
            self._scope_office_queryset(
                SealApplication.objects.select_related('seal', 'applicant', 'approver'), user),
            entities,
        )
        items = [{
            'id': item.id,
            'seal_name': item.seal.name if item.seal else '',
            'document_title': item.document_title,
            'purpose': item.purpose,
            'applicant': item.applicant.username if item.applicant else '',
            'approver': item.approver.username if item.approver else '',
            'use_date': item.use_date.strftime('%Y-%m-%d') if item.use_date else '',
            'copies': item.copies,
            'status': item.get_status_display() if hasattr(item, 'get_status_display') else item.status,
        } for item in queryset.order_by('-created_at')[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'seal_application'
        }

    def _filter_document_queryset(self, queryset, user):
        from django.db.models import Q

        if getattr(user, 'is_superuser', False):
            return queryset

        user_dept_id = self._get_user_department_id(user)
        published_scope = (
            Q(status='published') &
            (
                Q(target_users__id=user.id) |
                (Q(target_departments__id=user_dept_id) if user_dept_id else Q(pk__in=[])) |
                (Q(target_users__isnull=True) & Q(target_departments__isnull=True))
            )
        )
        return queryset.filter(
            Q(author=user) |
            Q(current_reviewer=user) |
            published_scope
        ).distinct()

    def _apply_document_filters(self, queryset, entities):
        status = entities.get('status')
        if status == 'approved':
            queryset = queryset.filter(status='approved')
        elif status == 'published':
            queryset = queryset.filter(status='published')
        elif status == 'draft':
            queryset = queryset.filter(status='draft')
        elif status == 'pending':
            queryset = queryset.filter(status__in=['pending', 'reviewing'])
        elif status == 'rejected':
            queryset = queryset.filter(status='rejected')
        return queryset

