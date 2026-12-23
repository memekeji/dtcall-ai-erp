# -*- coding: utf-8 -*-
"""composite 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class CompositeMixin:
    @staticmethod
    def _infer_composite_page_size(query: str) -> int:
        query_text = str(query or '')
        numeric_match = re.search(
            r'(?:前|取|显示|列出)\s*(\d{1,2})\s*(?:个|条)',
            query_text,
        )
        if numeric_match:
            return min(max(int(numeric_match.group(1)), 1), 50)

        chinese_match = re.search(
            r'(?:前|取|显示|列出)\s*([一二三四五六七八九十]{1,3})\s*(?:个|条)',
            query_text,
        )
        if chinese_match:
            chinese_digits = {
                '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
                '六': 6, '七': 7, '八': 8, '九': 9,
            }
            value_text = chinese_match.group(1)
            if value_text == '十':
                return 10
            if '十' in value_text:
                left, right = value_text.split('十', 1)
                value = chinese_digits.get(left, 1) * 10 + chinese_digits.get(right, 0)
                return min(max(value, 1), 50)
            return chinese_digits.get(value_text, 5)

        if any(marker in query_text for marker in ['部分', '一些', '几个', '少量']):
            return 5
        if any(marker in query_text for marker in ['全部', '所有', '每个', '各个']):
            return 50
        return min(get_default_page_size(), 10)

    def handle_composite_query(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        query_plan = dict(entities.get('composite_query') or {})
        if query_plan.get('mode') == 'related':
            related_handlers = {
                'customer': self._handle_customer_composite_query,
                'warehouse': self._handle_warehouse_composite_query,
                'project': self._handle_project_composite_query,
                'approval': self._handle_approval_composite_query,
                'department': self._handle_department_composite_query,
            }
            handler = related_handlers.get(query_plan.get('root_resource'))
            if handler:
                return handler(entities, user, query_plan)
        return self._handle_parallel_composite_query(entities, user, query_plan)

    def _handle_parallel_composite_query(
            self,
            entities: Dict[str, Any],
            user: User,
            query_plan: Dict[str, Any]) -> Dict[str, Any]:
        action = query_plan.get('action') or 'list'
        clean_entities = {
            key: value for key, value in entities.items()
            if key not in {'candidate_data_types', 'composite_query'}
        }
        sections = {}
        resource_actions = query_plan.get('resource_actions') or {}
        for resource in query_plan.get('resources') or []:
            specific_intent = self._map_data_type_to_specific_intent(
                resource,
                resource_actions.get(resource) or action,
                clean_entities,
            )
            if not specific_intent or specific_intent == 'composite_query':
                continue
            sections[resource] = self.execute_query(
                specific_intent,
                dict(clean_entities),
                user,
            )
        return {
            'type': 'composite',
            'mode': 'parallel',
            'root_resource': None,
            'resources': list(sections),
            'sections': sections,
            'data_type': 'composite',
        }

    def _handle_customer_composite_query(
            self,
            entities: Dict[str, Any],
            user: User,
            query_plan: Dict[str, Any]) -> Dict[str, Any]:
        from apps.customer.models import Customer, CustomerOrder, CustomerInvoice, Contact, FollowRecord

        customer_queryset = self._filter_customer_queryset(
            Customer.objects.select_related('customer_source', 'principal'),
            user,
            entities,
        )
        customer_name = entities.get('customer_name')
        customer_names = entities.get('customer_names') or self._split_named_values(customer_name)
        if customer_names:
            name_filter = models.Q()
            for name in customer_names:
                name_filter |= models.Q(name__icontains=name)
            customer_queryset = customer_queryset.filter(name_filter)
        customer_queryset = customer_queryset.order_by('-create_time')

        page = max(int(entities.get('page') or 1), 1)
        page_size = min(max(int(entities.get('page_size') or get_default_page_size()), 1), 50)
        start_index = (page - 1) * page_size
        scan_relations = self._related_plan_requires_scan(query_plan)
        if scan_relations:
            customers = list(customer_queryset[:200])
        else:
            customers = list(customer_queryset[start_index:start_index + page_size])
        customer_ids = [customer.id for customer in customers]
        resources = [
            resource for resource in query_plan.get('resources') or []
            if resource != 'customer'
        ]
        relation_maps = {}

        if 'order' in resources:
            orders = self._filter_customer_order_queryset(
                CustomerOrder.objects.select_related('customer'), user, entities
            ).filter(customer_id__in=customer_ids).order_by('-order_date', '-id')
            orders = self._apply_relation_item_filters(orders, 'order', query_plan)
            relation_maps['order'] = self._group_related_items(
                orders,
                'customer_id',
                self._serialize_customer_order,
                self._relation_aggregate_fields(query_plan, 'order'),
            )

        if 'invoice' in resources:
            invoices = self._filter_customer_invoice_queryset(
                CustomerInvoice.objects.select_related('customer'), user, entities
            ).filter(customer_id__in=customer_ids).order_by('-invoice_date', '-id')
            relation_maps['invoice'] = self._group_related_items(
                invoices,
                'customer_id',
                self._serialize_customer_invoice,
                self._relation_aggregate_fields(query_plan, 'invoice'),
            )

        if 'project' in resources:
            from apps.project.models import Project
            projects = self._filter_project_queryset(
                Project.objects.select_related('customer', 'manager'), user, entities
            ).filter(customer_id__in=customer_ids).order_by('-create_time', '-id')
            relation_maps['project'] = self._group_related_items(
                projects,
                'customer_id',
                self._serialize_customer_project,
                self._relation_aggregate_fields(query_plan, 'project'),
            )

        if 'followup' in resources:
            followups = self._apply_followup_filters(
                self._filter_followup_queryset(
                    FollowRecord.objects.select_related('customer', 'follow_user'), user
                ),
                entities,
            ).filter(customer_id__in=customer_ids).order_by('-follow_time', '-id')
            relation_maps['followup'] = self._group_related_items(
                followups,
                'customer_id',
                self._serialize_customer_followup,
                self._relation_aggregate_fields(query_plan, 'followup'),
            )

        if 'contact' in resources:
            contacts = self._filter_contact_queryset(
                Contact.objects.select_related('customer'), user
            ).filter(customer_id__in=customer_ids).order_by('-is_primary', 'id')
            relation_maps['contact'] = self._group_related_items(
                contacts,
                'customer_id',
                self._serialize_customer_contact,
                self._relation_aggregate_fields(query_plan, 'contact'),
            )

        if 'contract' in resources:
            from apps.contract.models import Contract
            customer_names = [customer.name for customer in customers]
            contracts = self._filter_contract_queryset(
                Contract.objects.all(), user, entities
            ).filter(
                models.Q(customer_id__in=customer_ids) |
                models.Q(customer__in=customer_names)
            ).order_by('-sign_time', '-id')
            contract_map = {customer.id: [] for customer in customers}
            customer_name_map = {customer.name: customer.id for customer in customers}
            for contract in contracts:
                customer_id = (
                    contract.customer_id
                    if contract.customer_id in contract_map
                    else customer_name_map.get(contract.customer)
                )
                if customer_id in contract_map:
                    contract_map[customer_id].append(self._serialize_customer_contract(contract))
            relation_maps['contract'] = self._finalize_related_groups(
                contract_map,
                self._relation_aggregate_fields(query_plan, 'contract'),
            )

        items = []
        for customer in customers:
            relations = {}
            for resource in resources:
                relation = relation_maps.get(resource, {}).get(customer.id)
                relations[resource] = relation or {'total': 0, 'items': []}
            items.append({
                'root': self._serialize_composite_customer(customer),
                'relations': relations,
            })

        items = self._apply_related_query_plan(items, query_plan)
        total = len(items) if query_plan.get('relation_filters') else customer_queryset.count()
        if scan_relations:
            limit = query_plan.get('limit') or page_size
            items = items[start_index:start_index + min(limit, page_size)]

        return {
            'type': 'composite',
            'mode': 'related',
            'root_resource': 'customer',
            'resources': ['customer', *resources],
            'items': items,
            'total': total,
            'page': page,
            'page_size': page_size,
            'data_type': 'composite',
        }

    def _handle_warehouse_composite_query(
            self,
            entities: Dict[str, Any],
            user: User,
            query_plan: Dict[str, Any]) -> Dict[str, Any]:
        from apps.inventory.access import warehouse_scope
        from apps.inventory.models import Inventory, InventoryAlert, StockIn, StockOut, Warehouse

        warehouse_queryset = self._apply_warehouse_filters(
            warehouse_scope(user, Warehouse.objects.all()), entities
        ).order_by('code')
        page, page_size, warehouses, scan_relations = self._paginate_composite_queryset(
            warehouse_queryset, entities, query_plan
        )
        warehouse_ids = [warehouse.id for warehouse in warehouses]
        resources = [
            resource for resource in query_plan.get('resources') or []
            if resource != 'warehouse'
        ]
        relation_maps = {}

        if 'inventory' in resources:
            inventories = self._apply_inventory_filters(
                Inventory.objects.select_related('item', 'warehouse', 'location'), entities
            ).filter(warehouse_id__in=warehouse_ids).order_by('item__code', 'id')
            inventories = self._apply_relation_item_filters(
                inventories, 'inventory', query_plan
            )
            relation_maps['inventory'] = self._group_related_items(
                inventories,
                'warehouse_id',
                self._serialize_warehouse_inventory,
                self._relation_aggregate_fields(query_plan, 'inventory'),
            )

        if 'stockin' in resources:
            stockins = self._apply_stock_movement_filters(
                StockIn.objects.select_related('warehouse', 'supplier'), entities
            ).filter(warehouse_id__in=warehouse_ids).order_by('-create_time', '-id')
            relation_maps['stockin'] = self._group_related_items(
                stockins,
                'warehouse_id',
                self._serialize_warehouse_stockin,
                self._relation_aggregate_fields(query_plan, 'stockin'),
            )

        if 'stockout' in resources:
            stockouts = self._apply_stock_movement_filters(
                StockOut.objects.select_related('warehouse', 'customer'), entities
            ).filter(warehouse_id__in=warehouse_ids).order_by('-create_time', '-id')
            relation_maps['stockout'] = self._group_related_items(
                stockouts,
                'warehouse_id',
                self._serialize_warehouse_stockout,
                self._relation_aggregate_fields(query_plan, 'stockout'),
            )

        if 'alert' in resources:
            alerts = self._filter_alert_queryset(
                InventoryAlert.objects.select_related('item', 'warehouse'), entities
            ).filter(warehouse_id__in=warehouse_ids).order_by('-create_time', '-id')
            alerts = self._apply_relation_item_filters(
                alerts, 'alert', query_plan
            )
            relation_maps['alert'] = self._group_related_items(
                alerts,
                'warehouse_id',
                self._serialize_warehouse_alert,
                self._relation_aggregate_fields(query_plan, 'alert'),
            )

        return self._build_related_composite_result(
            root_resource='warehouse',
            roots=warehouses,
            resources=resources,
            relation_maps=relation_maps,
            root_serializer=self._serialize_composite_warehouse,
            total=warehouse_queryset.count(),
            page=page,
            page_size=page_size,
            query_plan=query_plan,
            scan_relations=scan_relations,
        )

    def _handle_project_composite_query(
            self,
            entities: Dict[str, Any],
            user: User,
            query_plan: Dict[str, Any]) -> Dict[str, Any]:
        from apps.project.models import Project, ProjectDocument, WorkHour

        project_queryset = self._filter_project_queryset(
            Project.objects.select_related(
                'manager', 'customer', 'contract', 'contract__customer'
            ),
            user,
            entities,
        ).order_by('-create_time', '-id')
        project_name = entities.get('project_name') or entities.get('name')
        if project_name:
            project_queryset = project_queryset.filter(name__icontains=project_name)
        page, page_size, projects, scan_relations = self._paginate_composite_queryset(
            project_queryset, entities, query_plan
        )
        project_ids = [project.id for project in projects]
        resources = [
            resource for resource in query_plan.get('resources') or []
            if resource != 'project'
        ]
        relation_maps = {}

        if 'project_document' in resources:
            documents = self._filter_project_document_queryset(
                ProjectDocument.objects.select_related('project', 'creator'), user
            ).filter(project_id__in=project_ids).order_by('-create_time', '-id')
            relation_maps['project_document'] = self._group_related_items(
                documents,
                'project_id',
                self._serialize_project_document,
                self._relation_aggregate_fields(query_plan, 'project_document'),
            )

        if 'workhour' in resources:
            workhours = self._filter_workhour_queryset(
                WorkHour.objects.select_related('task', 'task__project', 'user'), user
            ).filter(task__project_id__in=project_ids).order_by('-work_date', '-id')
            grouped_workhours = {}
            for workhour in workhours:
                project_id = workhour.task.project_id
                grouped_workhours.setdefault(project_id, []).append(
                    self._serialize_project_workhour(workhour)
                )
            relation_maps['workhour'] = self._finalize_related_groups(
                grouped_workhours,
                self._relation_aggregate_fields(query_plan, 'workhour'),
            )

        if 'contract' in resources:
            grouped_contracts = {}
            for project in projects:
                contract = getattr(project, 'contract', None)
                if contract and not getattr(contract, 'delete_time', 0):
                    grouped_contracts.setdefault(project.id, []).append(
                        self._serialize_project_contract(contract)
                    )
            relation_maps['contract'] = self._finalize_related_groups(
                grouped_contracts,
                self._relation_aggregate_fields(query_plan, 'contract'),
            )

        return self._build_related_composite_result(
            root_resource='project',
            roots=projects,
            resources=resources,
            relation_maps=relation_maps,
            root_serializer=self._serialize_composite_project,
            total=project_queryset.count(),
            page=page,
            page_size=page_size,
            query_plan=query_plan,
            scan_relations=scan_relations,
        )

    def _handle_approval_composite_query(
            self,
            entities: Dict[str, Any],
            user: User,
            query_plan: Dict[str, Any]) -> Dict[str, Any]:
        from apps.approval.models import Approval, ApprovalRecord, ApprovalTask

        approval_queryset = self._apply_approval_filters(
            self._filter_approval_queryset(
                Approval.objects.select_related('flow', 'reviewer'), user
            ),
            entities,
        ).order_by('-create_time', '-id')
        if entities.get('scope') == 'created_by_me':
            approval_queryset = approval_queryset.filter(applicant_id=user.id)
        if entities.get('approval_task_scope') == 'pending_for_me':
            approval_queryset = approval_queryset.filter(
                tasks__handler=user,
                tasks__status='pending',
            ).distinct()
        page, page_size, approvals, scan_relations = self._paginate_composite_queryset(
            approval_queryset, entities, query_plan
        )
        approval_ids = [approval.id for approval in approvals]
        resources = [
            resource for resource in query_plan.get('resources') or []
            if resource != 'approval'
        ]
        relation_maps = {}

        if 'approval_record' in resources:
            records = self._apply_approval_record_filters(
                ApprovalRecord.objects.select_related('approval', 'handler'), entities
            ).filter(approval_id__in=approval_ids).order_by('create_time', 'id')
            relation_maps['approval_record'] = self._group_related_items(
                records,
                'approval_id',
                self._serialize_approval_record,
                self._relation_aggregate_fields(query_plan, 'approval_record'),
            )

        if 'approval_task' in resources:
            tasks = self._apply_approval_task_filters(
                self._filter_approval_task_queryset(
                    ApprovalTask.objects.select_related('approval', 'step', 'handler'), user
                ),
                entities,
            ).filter(approval_id__in=approval_ids).order_by('created_at', 'id')
            if entities.get('approval_task_scope') == 'pending_for_me':
                tasks = tasks.filter(handler=user, status='pending')
            relation_maps['approval_task'] = self._group_related_items(
                tasks,
                'approval_id',
                self._serialize_approval_task,
                self._relation_aggregate_fields(query_plan, 'approval_task'),
            )

        return self._build_related_composite_result(
            root_resource='approval',
            roots=approvals,
            resources=resources,
            relation_maps=relation_maps,
            root_serializer=self._serialize_composite_approval,
            total=approval_queryset.count(),
            page=page,
            page_size=page_size,
            query_plan=query_plan,
            scan_relations=scan_relations,
        )

    def _handle_department_composite_query(
            self,
            entities: Dict[str, Any],
            user: User,
            query_plan: Dict[str, Any]) -> Dict[str, Any]:
        from apps.department.models import Department
        from apps.finance.models import Expense
        from apps.user.models import Admin

        department_queryset = self._apply_department_filters(
            Department.objects.all(), entities
        ).order_by('id')
        page, page_size, departments, scan_relations = self._paginate_composite_queryset(
            department_queryset, entities, query_plan
        )
        department_ids = [department.id for department in departments]
        resources = [
            resource for resource in query_plan.get('resources') or []
            if resource != 'department'
        ]
        relation_maps = {}

        if 'employee' in resources:
            employees = self._apply_employee_filters(
                Admin.objects.filter(did__in=department_ids), entities
            ).order_by('id')
            relation_maps['employee'] = self._group_related_items(
                employees,
                'did',
                self._serialize_department_employee,
                self._relation_aggregate_fields(query_plan, 'employee'),
            )

        if 'finance_expense' in resources:
            expenses = self._apply_finance_expense_filters(
                Expense.objects.filter(did__in=department_ids), entities
            ).order_by('-create_time', '-id')
            relation_maps['finance_expense'] = self._group_related_items(
                expenses,
                'did',
                self._serialize_department_expense,
                self._relation_aggregate_fields(query_plan, 'finance_expense'),
            )

        return self._build_related_composite_result(
            root_resource='department',
            roots=departments,
            resources=resources,
            relation_maps=relation_maps,
            root_serializer=self._serialize_composite_department,
            total=department_queryset.count(),
            page=page,
            page_size=page_size,
            query_plan=query_plan,
            scan_relations=scan_relations,
        )

    @classmethod
    def _paginate_composite_queryset(cls, queryset, entities, query_plan=None):
        page = max(int(entities.get('page') or 1), 1)
        page_size = min(max(int(entities.get('page_size') or get_default_page_size()), 1), 50)
        start_index = (page - 1) * page_size
        scan_relations = cls._related_plan_requires_scan(query_plan)
        if scan_relations:
            roots = list(queryset[:200])
        else:
            roots = list(queryset[start_index:start_index + page_size])
        return page, page_size, roots, scan_relations

    @staticmethod
    def _build_related_composite_result(
            root_resource,
            roots,
            resources,
            relation_maps,
            root_serializer,
            total,
            page,
            page_size,
            query_plan=None,
            scan_relations=False):
        items = []
        for root in roots:
            relations = {
                resource: relation_maps.get(resource, {}).get(
                    root.id, {'total': 0, 'items': []}
                )
                for resource in resources
            }
            items.append({
                'root': root_serializer(root),
                'relations': relations,
            })
        items = QueryService._apply_related_query_plan(items, query_plan)
        if (query_plan or {}).get('relation_filters'):
            total = len(items)
        if scan_relations:
            start_index = (page - 1) * page_size
            limit = (query_plan or {}).get('limit') or page_size
            items = items[start_index:start_index + min(limit, page_size)]
        return {
            'type': 'composite',
            'mode': 'related',
            'root_resource': root_resource,
            'resources': [root_resource, *resources],
            'items': items,
            'total': total,
            'page': page,
            'page_size': page_size,
            'data_type': 'composite',
        }

    @staticmethod
    def _related_plan_requires_scan(query_plan):
        return bool(
            (query_plan or {}).get('relation_filters') or
            (query_plan or {}).get('relation_sort') or
            (query_plan or {}).get('relation_item_filters') or
            (query_plan or {}).get('relation_item_join')
        )

    @staticmethod
    def _relation_aggregate_fields(query_plan, resource):
        return ((query_plan or {}).get('relation_aggregates') or {}).get(resource) or []

    @staticmethod
    def _apply_related_query_plan(items, query_plan):
        planned_items = list(items or [])
        relation_orders = (query_plan or {}).get('relation_orders') or {}
        relation_limits = (query_plan or {}).get('relation_limits') or {}
        for item in planned_items:
            relations = item.get('relations') or {}
            for resource, order_spec in relation_orders.items():
                relation = relations.get(resource) or {}
                field = order_spec.get('field')
                reverse = order_spec.get('direction') != 'asc'
                if field:
                    relation['items'] = sorted(
                        relation.get('items') or [],
                        key=lambda relation_item: str(relation_item.get(field) or ''),
                        reverse=reverse,
                    )
            for resource, limit in relation_limits.items():
                relation = relations.get(resource) or {}
                relation['items'] = (relation.get('items') or [])[:max(int(limit), 0)]

        QueryService._apply_related_item_join(planned_items, query_plan)
        relation_filters = (query_plan or {}).get('relation_filters') or {}
        for resource, condition in relation_filters.items():
            if condition == 'missing':
                planned_items = [
                    item for item in planned_items
                    if (item.get('relations') or {}).get(resource, {}).get('total', 0) == 0
                ]
            elif condition == 'exists':
                planned_items = [
                    item for item in planned_items
                    if (item.get('relations') or {}).get(resource, {}).get('total', 0) > 0
                ]

        relation_sort = (query_plan or {}).get('relation_sort') or {}
        sort_resource = relation_sort.get('resource')
        if sort_resource:
            metric = relation_sort.get('metric') or 'count'
            reverse = relation_sort.get('direction') != 'asc'

            def sort_value(item):
                relation = (item.get('relations') or {}).get(sort_resource) or {}
                if metric == 'count':
                    return relation.get('total', 0)
                return (relation.get('aggregates') or {}).get(metric, 0)

            planned_items.sort(key=sort_value, reverse=reverse)
        return planned_items

    @staticmethod
    def _apply_related_item_join(items, query_plan):
        join_plan = (query_plan or {}).get('relation_item_join') or {}
        resources = join_plan.get('resources') or []
        field = join_plan.get('field')
        if len(resources) < 2 or not field:
            return
        for item in items:
            relations = item.get('relations') or {}
            value_sets = []
            for resource in resources:
                values = {
                    relation_item.get(field)
                    for relation_item in (relations.get(resource) or {}).get('items') or []
                    if relation_item.get(field) not in (None, '')
                }
                value_sets.append(values)
            shared_values = set.intersection(*value_sets) if value_sets else set()
            for resource in resources:
                relation = relations.get(resource) or {}
                filtered_items = [
                    relation_item for relation_item in relation.get('items') or []
                    if relation_item.get(field) in shared_values
                ]
                relation['items'] = filtered_items
                relation['total'] = len(filtered_items)

    def _apply_relation_item_filters(self, queryset, resource, query_plan):
        filters = ((query_plan or {}).get('relation_item_filters') or {}).get(resource) or {}
        if not filters:
            return queryset
        normalized_filters = dict(filters)
        time_range = normalized_filters.pop('time_range', None)
        if resource == 'order' and time_range:
            start_at, end_at = self._resolve_time_range(time_range)
            if start_at and end_at:
                normalized_filters['order_date__gte'] = start_at.date()
                normalized_filters['order_date__lt'] = end_at.date()
        if resource == 'alert' and normalized_filters.get('status') == 'pending':
            normalized_filters['status'] = 1
        return queryset.filter(**normalized_filters)

    @staticmethod
    def _group_related_items(
            queryset, relation_field, serializer, aggregate_fields=None):
        grouped = {}
        for item in queryset:
            relation_id = getattr(item, relation_field)
            grouped.setdefault(relation_id, []).append(serializer(item))
        return QueryService._finalize_related_groups(grouped, aggregate_fields)

    @staticmethod
    def _finalize_related_groups(grouped, aggregate_fields=None):
        finalized = {}
        for relation_id, items in grouped.items():
            relation = {
                'total': len(items),
                'items': items[:10],
            }
            if aggregate_fields:
                relation['aggregates'] = {
                    field: sum(
                        (item.get(field) or 0 for item in items),
                        0,
                    )
                    for field in aggregate_fields
                }
            finalized[relation_id] = relation
        return finalized

    @staticmethod
    def _serialize_composite_customer(customer):
        return {
            'id': customer.id,
            'name': customer.name,
            'status': customer.intent_status,
            'address': customer.address,
            'belong_to': customer.principal.name if customer.principal else '未分配',
        }

    @staticmethod
    def _serialize_customer_order(order):
        return {
            'id': order.id,
            'order_number': order.order_number,
            'product_name': order.product_name,
            'amount': order.amount,
            'status': order.status,
            'order_date': order.order_date.strftime('%Y-%m-%d') if order.order_date else '',
        }

    @staticmethod
    def _serialize_customer_invoice(invoice):
        return {
            'id': invoice.id,
            'invoice_number': invoice.invoice_number,
            'amount': invoice.amount,
            'status': invoice.status,
            'invoice_date': invoice.invoice_date.strftime('%Y-%m-%d') if invoice.invoice_date else '',
        }

    @staticmethod
    def _serialize_customer_project(project):
        return {
            'id': project.id,
            'name': project.name,
            'code': project.code,
            'status': project.get_status_display() if hasattr(project, 'get_status_display') else project.status,
            'progress': project.progress,
        }

    @staticmethod
    def _serialize_customer_followup(followup):
        return {
            'id': followup.id,
            'follow_type': followup.follow_type,
            'content': followup.content,
            'follow_user': followup.follow_user.username if followup.follow_user else '',
            'follow_time': followup.follow_time.strftime('%Y-%m-%d %H:%M') if followup.follow_time else '',
        }

    @staticmethod
    def _serialize_customer_contact(contact):
        return {
            'id': contact.id,
            'name': contact.contact_person,
            'phone': contact.phone,
            'position': contact.position or '',
            'email': contact.email or '',
            'is_primary': contact.is_primary,
        }

    @staticmethod
    def _serialize_customer_contract(contract):
        import time
        return {
            'id': contract.id,
            'contract_number': contract.code,
            'name': contract.name,
            'amount': contract.cost,
            'status': contract.check_status,
            'sign_date': time.strftime('%Y-%m-%d', time.localtime(contract.sign_time)) if contract.sign_time else '',
        }

    @staticmethod
    def _serialize_composite_warehouse(warehouse):
        return {
            'id': warehouse.id,
            'name': warehouse.name,
            'code': warehouse.code,
            'status': warehouse.get_status_display() if hasattr(warehouse, 'get_status_display') else warehouse.status,
        }

    @staticmethod
    def _serialize_composite_department(department):
        return {
            'id': department.id,
            'name': department.name,
            'parent_id': department.pid,
        }

    @staticmethod
    def _serialize_department_employee(employee):
        return {
            'id': employee.id,
            'name': employee.name or employee.username,
            'status': '在职' if employee.status == 1 else '离职' if employee.status == 2 else '其他',
            'position': employee.position_name,
        }

    @staticmethod
    def _serialize_department_expense(expense):
        return {
            'id': expense.id,
            'code': expense.code,
            'cost': expense.cost,
            'pay_status': '已打款' if expense.pay_status == 1 else '待打款',
        }

    @staticmethod
    def _serialize_warehouse_inventory(inventory):
        return {
            'id': inventory.id,
            'item_code': inventory.item.code,
            'item_name': inventory.item.name,
            'quantity': inventory.quantity,
            'available_quantity': inventory.available_quantity,
            'status': inventory.status,
        }

    @staticmethod
    def _serialize_warehouse_stockin(stockin):
        return {
            'id': stockin.id,
            'code': stockin.code,
            'type': stockin.get_stock_in_type_display() if hasattr(stockin, 'get_stock_in_type_display') else stockin.stock_in_type,
            'total_quantity': stockin.total_quantity,
            'total_amount': stockin.total_amount,
            'status': stockin.get_status_display() if hasattr(stockin, 'get_status_display') else stockin.status,
        }

    @staticmethod
    def _serialize_warehouse_stockout(stockout):
        return {
            'id': stockout.id,
            'code': stockout.code,
            'type': stockout.get_stock_out_type_display() if hasattr(stockout, 'get_stock_out_type_display') else stockout.stock_out_type,
            'total_quantity': stockout.total_quantity,
            'total_amount': stockout.total_amount,
            'status': stockout.get_status_display() if hasattr(stockout, 'get_status_display') else stockout.status,
        }

    @staticmethod
    def _serialize_warehouse_alert(alert):
        return {
            'id': alert.id,
            'item_code': alert.item.code,
            'item_name': alert.item.name,
            'alert_type': alert.get_alert_type_display() if hasattr(alert, 'get_alert_type_display') else alert.alert_type,
            'current_quantity': alert.current_quantity,
            'threshold_value': alert.threshold_value,
            'message': alert.message,
            'status': alert.status,
        }

    @staticmethod
    def _serialize_composite_project(project):
        return {
            'id': project.id,
            'name': project.name,
            'code': project.code,
            'status': project.get_status_display() if hasattr(project, 'get_status_display') else project.status,
            'progress': project.progress,
            'budget': project.budget,
            'actual_cost': project.actual_cost,
        }

    @staticmethod
    def _serialize_project_contract(contract):
        return {
            'id': contract.id,
            'contract_number': contract.contract_number,
            'name': contract.name,
            'amount': contract.amount,
            'status': contract.status,
            'sign_date': contract.sign_date.strftime('%Y-%m-%d') if contract.sign_date else '',
        }

    @staticmethod
    def _serialize_project_document(document):
        return {
            'id': document.id,
            'title': document.title,
            'file_path': document.file_path,
            'creator': document.creator.username if document.creator else '',
        }

    @staticmethod
    def _serialize_project_workhour(workhour):
        return {
            'id': workhour.id,
            'task_title': workhour.task.title,
            'user_name': workhour.user.username,
            'work_date': workhour.work_date.strftime('%Y-%m-%d'),
            'hours': workhour.hours,
            'description': workhour.description,
        }

    @staticmethod
    def _serialize_composite_approval(approval):
        return {
            'id': approval.id,
            'name': approval.title,
            'flow': approval.flow.name if approval.flow else '',
            'status': approval.get_status_display() if hasattr(approval, 'get_status_display') else approval.status,
        }

    @staticmethod
    def _serialize_approval_record(record):
        return {
            'id': record.id,
            'step_name': record.step_name,
            'action': record.action,
            'comment': record.comment,
            'handler': record.handler.username if record.handler else '',
        }

    @staticmethod
    def _serialize_approval_task(task):
        return {
            'id': task.id,
            'step_name': task.step.step_name if task.step else '',
            'status': task.status,
            'result': task.result,
            'handler': task.handler.username if task.handler else '',
        }

    # 意图处理函数
