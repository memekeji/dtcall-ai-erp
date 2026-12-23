# -*- coding: utf-8 -*-
"""intent 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class IntentMixin:
    def resolve_specific_intent(
            self,
            query: str,
            intent_result: Dict[str, Any] | None = None,
            context: Dict[str, Any] | None = None) -> tuple[str, Dict[str, Any]]:
        intent_result = intent_result or {}
        context = context or {}
        entities = dict(intent_result.get('entities') or {})
        data_type = intent_result.get('data_type')
        action = intent_result.get('action') or 'query'

        if intent_result.get('time_range'):
            entities['time_range'] = intent_result.get('time_range')
        if intent_result.get('status'):
            entities['status'] = intent_result.get('status')
        if intent_result.get('customer_name'):
            entities['customer_name'] = intent_result.get('customer_name')

        data_type, action, entities = self._apply_query_context(
            query, data_type, action, entities, context)
        entities = self._normalize_query_entities(query, data_type, entities)

        if action in {'list', 'detail', 'summary', 'query', 'count'}:
            action = self._infer_query_action(query, action)
        else:
            action = 'list'

        from apps.ai.services.project_mcp_service import project_mcp_service
        query_plan = project_mcp_service.build_query_plan(
            query,
            {
                **intent_result,
                'data_type': data_type,
                'action': action,
                'entities': entities,
            },
        )
        if query_plan.get('type') == 'composite':
            if not entities.get('page_size'):
                entities['page_size'] = self._infer_composite_page_size(query)
            entities['composite_query'] = query_plan
            logger.info(
                'AI组合查询映射: mode=%s root=%s resources=%s',
                query_plan.get('mode'),
                query_plan.get('root_resource'),
                query_plan.get('resources'),
            )
            return 'composite_query', entities

        specific_intent = self._map_data_type_to_specific_intent(data_type, action, entities)
        if specific_intent:
            logger.info(
                f"AI意图映射: intent={intent_result.get('intent')} data_type={data_type} action={action} specific_intent={specific_intent}")
            return specific_intent, entities

        if data_type or intent_result.get('source') == 'ai':
            logger.warning(
                f"AI意图未映射到可执行查询处理器: data_type={data_type}, action={action}")
            return 'ai_chat', entities

        return self.recognize_intent(query)

    def _normalize_query_entities(
            self,
            query: str,
            data_type: str | None,
            entities: Dict[str, Any]) -> Dict[str, Any]:
        normalized = dict(entities or {})
        customer_name = normalized.get('customer_name')
        if customer_name:
            customer_names = self._split_named_values(customer_name)
            if customer_names:
                normalized['customer_names'] = customer_names
        elif not normalized.get('customer_names'):
            inferred_customer_names = self._extract_multiple_customer_names(query)
            if inferred_customer_names:
                normalized['customer_names'] = inferred_customer_names

        department_names = self._extract_department_names(query)
        if department_names:
            normalized['department_names'] = department_names

        recent_days_match = re.search(r'最近\s*(\d{1,3})\s*天', str(query or ''))
        if recent_days_match:
            normalized['days_back'] = min(max(int(recent_days_match.group(1)), 1), 3650)
        if '我发起' in str(query or ''):
            normalized['scope'] = 'created_by_me'
        if any(marker in str(query or '') for marker in ('轮到我审批', '待我审批', '由我审批')):
            normalized['approval_task_scope'] = 'pending_for_me'

        status = normalized.get('status')
        if status is None:
            return normalized

        status_text = str(status).strip().lower()
        status_aliases = {
            'customer': {
                '成交': 'deal',
                '签约': 'deal',
                '已成交': 'deal',
                'deal': 'deal',
                '潜在': 'potential',
                '潜在客户': 'potential',
                'potential': 'potential',
            },
            'order': {
                '待处理': 'pending',
                '待确认': 'pending',
                '已确认': 'confirmed',
                '处理中': 'processing',
                '进行中': 'processing',
                '已发货': 'shipped',
                '已交付': 'delivered',
                '已完成': 'completed',
                '完成': 'completed',
                '已取消': 'cancelled',
                '已作废': 'cancelled',
            },
            'invoice': {
                '草稿': 'draft',
                '未开票': 'draft',
                '未开具': 'draft',
                'unissued': 'draft',
                '已开票': 'issued',
                '已开具': 'issued',
                '已发送': 'sent',
                '已收到': 'received',
                '已付款': 'paid',
                '已作废': 'cancelled',
                '已取消': 'cancelled',
            },
            'contract': {
                '待审核': 'pending',
                '待审批': 'pending',
                '审核中': 'reviewing',
                '审批中': 'reviewing',
                '已生效': 'effective',
                '生效': 'effective',
                '有效': 'effective',
                '审核通过': 'approved',
                '已通过': 'approved',
                '审核不通过': 'rejected',
                '已驳回': 'rejected',
                '已拒绝': 'rejected',
                '已撤销': 'cancelled',
                '已取消': 'cancelled',
                '已过期': 'expired',
                '到期': 'expired',
            },
            'project': {
                '未开始': 'pending',
                '待开始': 'pending',
                '进行中': 'in_progress',
                '处理中': 'in_progress',
                '已完成': 'completed',
                '完成': 'completed',
                '已关闭': 'closed',
                '已暂停': 'paused',
                '暂停': 'paused',
            },
        }
        normalized['status'] = status_aliases.get(data_type, {}).get(status_text, status)
        return normalized

    @staticmethod
    def _split_named_values(value: Any) -> list[str]:
        if isinstance(value, (list, tuple, set)):
            values = value
        else:
            values = re.split(r'[,，、]|\s+(?:和|及|与|以及)\s*', str(value or ''))
        return [str(item).strip() for item in values if str(item).strip()]

    @staticmethod
    def _extract_department_names(query: str) -> list[str]:
        query_text = str(query or '')
        if query_text.startswith(('各部门', '每个部门', '各个部门', '所有部门')):
            return []
        names = []
        generic_names = {'部门', '各部门', '每个部门', '各个部门', '所有部门'}
        first_match = re.search(r'^([^\s和、,，及与]{1,12}部)', query_text)
        if first_match and first_match.group(1) not in generic_names:
            names.append(first_match.group(1))
        for match in re.finditer(r'[和、,，及与]([^\s和、,，及与]{1,12}部)', query_text):
            name = match.group(1)
            if name not in generic_names and name not in names:
                names.append(name)
        return names

    @staticmethod
    def _extract_multiple_customer_names(query: str) -> list[str]:
        query_text = str(query or '').strip()
        match = re.search(
            r'^(?:查询|查一下|查看|看看|列出)?\s*(.+?)\s*(?:和|与|及|、)\s*(.+?)\s*(?:各有|各自|分别)',
            query_text,
        )
        if not match:
            return []
        generic_names = {
            '客户', '订单', '项目', '合同', '仓库', '部门', '员工', '报销', '发票',
            '金额', '状态', '数量', '负责人', '日期', '时间', '明细',
        }
        names = [
            value.strip(' ，,的')
            for value in match.groups()
        ]
        generic_scope_pattern = re.compile(
            r'^(?:每个|各个|各|全部|所有|哪些|哪个|什么|最近|最新|最后)'
        )
        if any(
                not name or
                name in generic_names or
                generic_scope_pattern.search(name)
                for name in names):
            return []
        return names

    def _apply_query_context(
            self,
            query: str,
            data_type: str | None,
            action: str,
            entities: Dict[str, Any],
            context: Dict[str, Any]) -> tuple[str | None, str, Dict[str, Any]]:
        query_lower = (query or '').lower()
        merged_entities = dict(entities or {})
        previous = context.get('previous_query') or {}
        previous_intent = previous.get('specific_intent') or previous.get('intent')
        previous_entities = dict(previous.get('entities') or {})
        if previous.get('status') and 'status' not in previous_entities:
            previous_entities['status'] = previous.get('status')
        if previous.get('time_range') and 'time_range' not in previous_entities:
            previous_entities['time_range'] = previous.get('time_range')

        previous_specific = self._get_data_type_from_specific_intent(previous_intent)
        if not data_type and previous_specific:
            follow_up_keywords = ['本月', '这个月', '上月', '上个月', '今天', '昨天', '昨日', '数量', '多少', '几个', '有几个', '明细', '列表', '看下', '看一下', '继续', '还有', '最近', '前']
            numeric_follow_up = re.fullmatch(r'前\s*[0-9一二三四五六七八九十]+\s*个', query_lower)
            if any(keyword in query_lower for keyword in follow_up_keywords) or numeric_follow_up:
                data_type = previous_specific
                merged_entities = {**previous_entities, **merged_entities}

        # 显式金额类问法优先路由到订单金额查询，避免误落到报销列表
        if any(keyword in query_lower for keyword in ['成交订单', '订单成交', '订单金额', '订单总额', '成交金额', '成交额']):
            data_type = 'order'
            if any(keyword in query_lower for keyword in ['总额', '金额', '成交额', '合计', '汇总']):
                action = 'summary'
            elif '多少' in query_lower:
                action = 'count'

        if any(keyword in query_lower for keyword in ['合同金额', '合同总额', '合同金额总和', '合同总金额', '签约金额', '签约总额']):
            data_type = 'contract'
            action = 'summary'

        # 承接短追问中的时间范围，如“而且是问的本月的”
        if (
            previous_intent in {'order_total', 'order_total_this_month', 'order_total_last_month'} and
            any(keyword in query_lower for keyword in ['本月', '这个月', '上月', '上个月', '今天', '昨日', '昨天']) and
            not any(keyword in query_lower for keyword in ['客户', '合同', '项目', '报销', '发票', '回款', '审批', '网盘'])
        ):
            data_type = 'order'
            action = 'summary'

        if previous_intent in {'approval_task_list', 'approval_task_count'} and any(keyword in query_lower for keyword in ['数量', '多少', '几个', '有几个', '总数']):
            data_type = 'approval_task'
            action = 'count'
            merged_entities = {**previous_entities, **merged_entities}

        if previous_intent in {'project_list_in_progress', 'project_count_in_progress'} and any(keyword in query_lower for keyword in ['数量', '多少', '几个', '有几个']):
            data_type = 'project'
            action = 'count'
            merged_entities = {**previous_entities, **merged_entities}
            merged_entities.setdefault('status', '进行中')

        if previous_intent in {'project_list', 'project_count'} and any(keyword in query_lower for keyword in ['进行中', '在进行']):
            data_type = 'project'
            merged_entities = {**previous_entities, **merged_entities}
            merged_entities['status'] = '进行中'
            action = 'count' if any(keyword in query_lower for keyword in ['数量', '多少', '几个', '有几个']) else 'list'

        if previous_intent in {'disk_share_list', 'disk_share_count'} and any(keyword in query_lower for keyword in ['数量', '多少', '几个', '有几个']):
            data_type = 'disk_share'
            action = 'count'
            merged_entities = {**previous_entities, **merged_entities}

        if any(keyword in query_lower for keyword in ['本月', '这个月']):
            merged_entities['time_range'] = 'this_month'
        elif any(keyword in query_lower for keyword in ['上月', '上个月']):
            merged_entities['time_range'] = 'last_month'
        elif '今天' in query_lower:
            merged_entities['time_range'] = 'today'
        elif any(keyword in query_lower for keyword in ['昨天', '昨日']):
            merged_entities['time_range'] = 'yesterday'

        return data_type, action, merged_entities

    def _infer_query_action(self, query: str, action: str) -> str:
        query_lower = (query or '').lower()
        if action == 'summary':
            return 'summary'
        if action == 'count':
            return 'count'
        if any(keyword in query_lower for keyword in ['总额', '金额', '成交额', '合计', '汇总']):
            return 'summary'
        if any(keyword in query_lower for keyword in ['多少', '数量', '总数', '统计', '合计']):
            return 'count'
        if any(keyword in query_lower for keyword in ['看', '看看', '看下', '看一下', '查', '查下', '查一下', '列出', '展示', '明细', '记录', '有哪些']):
            return 'list'
        return 'list'

    def _map_data_type_to_specific_intent(self, data_type: str | None, action: str, entities: Dict[str, Any] | None = None) -> str | None:
        if not data_type:
            return None
        entities = entities or {}
        action_type = 'count' if action == 'count' else 'summary' if action == 'summary' else 'list'
        mapping = {
            'customer': {'count': 'customer_count', 'list': 'customer_list'},
            'order': {'count': 'order_count', 'list': 'order_list', 'summary': 'order_total'},
            'contract': {'count': 'contract_count', 'list': 'contract_list'},
            'project': {'count': 'project_count', 'list': 'project_list', 'summary': 'project_budget_total'},
            'invoice': {'count': 'invoice_count', 'list': 'invoice_list'},
            'employee': {'count': 'employee_count', 'list': 'employee_list'},
            'department': {'count': 'department_count', 'list': 'department_list'},
            'finance': {'count': 'finance_expense_count', 'list': 'finance_expense_list'},
            'finance_expense': {
                'count': 'finance_expense_count',
                'list': 'finance_expense_list',
                'summary': 'finance_expense_total',
            },
            'finance_invoice': {'count': 'finance_invoice_count', 'list': 'finance_invoice_list'},
            'finance_income': {'count': 'finance_income_count', 'list': 'finance_income_list'},
            'finance_order_record': {'count': 'finance_order_record_count', 'list': 'finance_order_record_list'},
            'finance_account': {'count': 'finance_account_count', 'list': 'finance_account_list'},
            'finance_budget': {'count': 'finance_budget_count', 'list': 'finance_budget_list'},
            'finance_receivable': {'count': 'finance_receivable_count', 'list': 'finance_receivable_list'},
            'finance_payable': {'count': 'finance_payable_count', 'list': 'finance_payable_list'},
            'finance_bank_transaction': {'count': 'finance_bank_transaction_count', 'list': 'finance_bank_transaction_list'},
            'ai_model_config': {'count': 'ai_model_config_count', 'list': 'ai_model_config_list'},
            'ai_knowledge_base': {'count': 'ai_knowledge_base_count', 'list': 'ai_knowledge_base_list'},
            'ai_task': {'count': 'ai_task_count', 'list': 'ai_task_list'},
            'ai_workflow': {'count': 'ai_workflow_count', 'list': 'ai_workflow_list'},
            'supply_chain_forecast': {'count': 'supply_chain_forecast_count', 'list': 'supply_chain_forecast_list'},
            'supply_chain_outsource': {'count': 'supply_chain_outsource_count', 'list': 'supply_chain_outsource_list'},
            'supply_chain_pr_review': {'count': 'supply_chain_pr_review_count', 'list': 'supply_chain_pr_review_list'},
            'supply_chain_price_review': {'count': 'supply_chain_price_review_count', 'list': 'supply_chain_price_review_list'},
            'supply_chain_sample': {'count': 'supply_chain_sample_count', 'list': 'supply_chain_sample_list'},
            'expense': {'count': 'finance_expense_count', 'list': 'finance_expense_list'},
            'income': {'count': 'finance_income_count', 'list': 'finance_income_list'},
            'production': {'count': 'production_plan_count', 'list': 'production_plan_list'},
            'production_plan': {'count': 'production_plan_count', 'list': 'production_plan_list'},
            'production_task': {'count': 'production_task_count', 'list': 'production_task_list'},
            'production_equipment': {'count': 'production_equipment_count', 'list': 'production_equipment_list'},
            'production_procedure': {'count': 'production_procedure_count', 'list': 'production_procedure_list'},
            'reward_punishment': {'count': 'reward_punishment_count', 'list': 'reward_punishment_list'},
            'employee_care': {'count': 'employee_care_count', 'list': 'employee_care_list'},
            'procedureset': {'count': 'procedureset_count', 'list': 'procedureset_list'},
            'bom': {'count': 'bom_count', 'list': 'bom_list'},
            'process': {'count': 'process_count', 'list': 'process_list'},
            'quality_check': {'count': 'quality_check_count', 'list': 'quality_check_list'},
            'datacollection': {'count': 'datacollection_count', 'list': 'datacollection_list'},
            'supplier': {'count': 'supplier_count', 'list': 'supplier_list'},
            'product': {'count': 'product_count', 'list': 'product_list'},
            'inventory': {'count': 'inventory_count', 'list': 'inventory_list'},
            'warehouse': {'count': 'warehouse_count', 'list': 'warehouse_list'},
            'stockin': {'count': 'stockin_count', 'list': 'stockin_list'},
            'stockout': {'count': 'stockout_count', 'list': 'stockout_list'},
            'alert': {'count': 'alert_count', 'list': 'alert_list'},
            'followup': {'count': 'followup_count', 'list': 'followup_list'},
            'disk': {'count': 'disk_count', 'list': 'disk_list'},
            'disk_folder': {'count': 'disk_folder_count', 'list': 'disk_folder_list'},
            'disk_share': {'count': 'disk_share_count', 'list': 'disk_share_list'},
            'approval': {'count': 'approval_count', 'list': 'approval_list'},
            'approval_type': {'count': 'approval_type_count', 'list': 'approval_type_list'},
            'approval_step': {'count': 'approval_step_count', 'list': 'approval_step_list'},
            'approval_record': {'count': 'approval_record_count', 'list': 'approval_record_list'},
            'approval_flow_edge': {'count': 'approval_flow_edge_count', 'list': 'approval_flow_edge_list'},
            'approval_flow': {'count': 'approval_flow_count', 'list': 'approval_flow_list'},
            'approval_task': {'count': 'approval_task_count', 'list': 'approval_task_list'},
            'task': {'count': 'task_count', 'list': 'task_list'},
            'workhour': {'count': 'workhour_count', 'list': 'workhour_list'},
            'message': {'count': 'message_count', 'list': 'message_list'},
            'notice': {'count': 'notice_count', 'list': 'notice_list'},
            'contact': {'count': 'contact_count', 'list': 'contact_list'},
            'project_document': {'count': 'project_document_count', 'list': 'project_document_list'},
            'project_stage': {'count': 'project_stage_count', 'list': 'project_stage_list'},
            'project_category': {'count': 'project_category_count', 'list': 'project_category_list'},
            'work_type': {'count': 'work_type_count', 'list': 'work_type_list'},
            'document': {'count': 'document_count', 'list': 'document_list'},
            'document_category': {'count': 'document_category_count', 'list': 'document_category_list'},
            'asset': {'count': 'asset_count', 'list': 'asset_list'},
            'asset_category': {'count': 'asset_category_count', 'list': 'asset_category_list'},
            'asset_brand': {'count': 'asset_brand_count', 'list': 'asset_brand_list'},
            'asset_repair': {'count': 'asset_repair_count', 'list': 'asset_repair_list'},
            'vehicle': {'count': 'vehicle_count', 'list': 'vehicle_list'},
            'vehicle_maintenance': {'count': 'vehicle_maintenance_count', 'list': 'vehicle_maintenance_list'},
            'vehicle_fee': {'count': 'vehicle_fee_count', 'list': 'vehicle_fee_list'},
            'vehicle_oil': {'count': 'vehicle_oil_count', 'list': 'vehicle_oil_list'},
            'seal': {'count': 'seal_count', 'list': 'seal_list'},
            'seal_application': {'count': 'seal_application_count', 'list': 'seal_application_list'},
            'payment': {'count': 'payment_count', 'list': 'payment_list'},
            'meeting_room': {'count': 'meeting_room_count', 'list': 'meeting_room_list'},
            'meeting_reservation': {'count': 'meeting_reservation_count', 'list': 'meeting_reservation_list'},
            'meeting_minutes': {'count': 'meeting_minutes_count', 'list': 'meeting_minutes_list'},
            'meeting': {'count': 'meeting_count', 'list': 'meeting_list'},
            'schedule': {'count': 'schedule_count', 'list': 'schedule_list'},
            'enterprise': {'count': 'enterprise_count', 'list': 'enterprise_list'},
            'position': {'count': 'position_count', 'list': 'position_list'},
            'work_record': {'count': 'work_record_count', 'list': 'work_record_list'},
            'work_report': {'count': 'work_report_count', 'list': 'work_report_list'},
            'personal_task': {'count': 'personal_task_count', 'list': 'personal_task_list'},
            'personal_note': {'count': 'personal_note_count', 'list': 'personal_note_list'},
            'personal_contact': {'count': 'personal_contact_count', 'list': 'personal_contact_list'},
        }
        specific_intent = mapping.get(data_type, {}).get(action_type)
        if data_type == 'contract' and action_type == 'summary':
            return 'contract_total'
        if data_type == 'order' and action_type == 'summary':
            if entities.get('time_range') == 'this_month':
                return 'order_total_this_month'
            if entities.get('time_range') == 'last_month':
                return 'order_total_last_month'
        if data_type == 'customer':
            status = entities.get('status')
            if status == 'deal':
                if action_type == 'count':
                    return 'customer_count_deal'
                if entities.get('time_range') == 'this_month':
                    return 'customer_deal_this_month'
                if entities.get('time_range') == 'last_month':
                    return 'customer_deal_last_month'
                return 'customer_list_deal'
            if status == 'potential':
                return 'customer_count_potential' if action_type == 'count' else 'customer_list_potential'
        if data_type == 'project':
            status = entities.get('status')
            if status in {'进行中', 'in_progress'}:
                return 'project_count_in_progress' if action_type == 'count' else 'project_list_in_progress'
            if status in {'已完成', 'completed'}:
                return 'project_count_completed' if action_type == 'count' else 'project_list_completed'
            if status in {'已暂停', 'paused'} and action_type == 'count':
                return 'project_count_paused'
        return specific_intent

    def _get_data_type_from_specific_intent(self, specific_intent: str | None) -> str | None:
        if not specific_intent:
            return None
        prefixes = [
            'customer',
            'order',
            'contract',
            'project_document',
            'project_stage',
            'project_category',
            'work_type',
            'project',
            'seal_application',
            'invoice',
            'asset_repair',
            'asset_category',
            'asset_brand',
            'asset',
            'vehicle_maintenance',
            'vehicle_fee',
            'vehicle_oil',
            'vehicle',
            'seal',
            'employee',
            'department',
            'finance_expense',
            'finance_invoice',
            'finance_income',
            'finance_order_record',
            'finance_bank_transaction',
            'finance_receivable',
            'finance_payable',
            'finance_account',
            'finance_budget',
            'ai_model_config',
            'ai_knowledge_base',
            'ai_workflow',
            'ai_task',
            'supply_chain_price_review',
            'supply_chain_pr_review',
            'supply_chain_forecast',
            'supply_chain_outsource',
            'supply_chain_sample',
            'production_plan',
            'production_task',
            'production_equipment',
            'production_procedure',
            'reward_punishment',
            'employee_care',
            'procedureset',
            'bom',
            'process',
            'quality_check',
            'datacollection',
            'supplier',
            'product',
            'inventory',
            'warehouse',
            'stockin',
            'stockout',
            'alert',
            'followup',
            'approval_type',
            'approval_step',
            'approval_record',
            'approval_flow_edge',
            'approval_flow',
            'approval_task',
            'approval',
            'task',
            'message',
            'notice',
            'contact',
            'document_category',
            'document',
            'payment',
            'meeting_reservation',
            'meeting_minutes',
            'meeting_room',
            'meeting',
            'schedule',
            'enterprise',
            'position',
            'work_record',
            'work_report',
            'personal_task',
            'personal_note',
            'personal_contact',
            'disk_folder',
            'disk_share',
            'disk',
        ]
        for prefix in prefixes:
            if specific_intent.startswith(prefix):
                return prefix
        return None

    def recognize_intent(self, query: str) -> tuple[str, Dict[str, Any]]:
        """识别用户意图

        Args:
            query: 用户查询文本

        Returns:
            tuple[str, Dict[str, Any]]: 意图和实体
        """
        query_lower = query.lower()
        entities = {}
        intent = None
        owned_scope_keywords = ['我负责的', '我名下的', '我的']

        if self._is_explicit_legacy_write_request(query_lower):
            return 'ai_chat', {'unsupported': '请通过 AI 对话的 MCP 工具生成并确认写操作'}
        # 通用问候意图
        if any(keyword in query_lower for keyword in ['你好', '您好', 'hi', 'hello', '早上好', '下午好', '晚上好']):
            intent = 'greeting'
        elif any(keyword in query_lower for keyword in ['网盘分享', '文件分享', '分享链接', '共享链接', '分享码', '提取码']):
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'disk_share_count'
            else:
                intent = 'disk_share_list'
        elif any(keyword in query_lower for keyword in ['我分享的文件链接', '我分享的链接', '我创建的分享', '我发起的分享']):
            entities['scope'] = 'created_by_me'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'disk_share_count'
            else:
                intent = 'disk_share_list'
        elif any(keyword in query_lower for keyword in ['共享给我的网盘文件', '共享给我的文件', '别人分享给我的文件', '分享给我的文件']):
            entities['scope'] = 'shared_to_me'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'disk_count'
            else:
                intent = 'disk_list'
        elif any(keyword in query_lower for keyword in ['网盘文件夹', '共享文件夹', '文件夹']):
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'disk_folder_count'
            else:
                intent = 'disk_folder_list'
        elif any(keyword in query_lower for keyword in ['项目资料', '项目附件', '项目文件', '项目文档']):
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'project_document_count'
            else:
                intent = 'project_document_list'
        elif any(keyword in query_lower for keyword in ['网盘', '共享文件', '共享资料', '文件', '资料', '附件']):
            if '收藏' in query_lower or '星标' in query_lower:
                entities['status'] = 'starred'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'disk_count'
            else:
                intent = 'disk_list'
        elif any(keyword in query_lower for keyword in ['已审批', '已处理审批', '我审批的', '我已审批的', '审批过的流程']):
            entities['status'] = 'completed'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'approval_task_count'
            else:
                intent = 'approval_task_list'
        elif any(keyword in query_lower for keyword in ['待审批', '待办审批', '审批任务', '待办流程']):
            entities['status'] = 'pending'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'approval_task_count'
            else:
                intent = 'approval_task_list'
        elif any(keyword in query_lower for keyword in ['流程连线', '审批连线', '节点连线', '流程路径']):
            self._extract_approval_detail_entities(query_lower, entities, 'approval_flow_edge')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'approval_flow_edge_count'
            else:
                intent = 'approval_flow_edge_list'
        elif any(keyword in query_lower for keyword in ['审批步骤', '流程步骤', '审批节点', '流程节点']):
            self._extract_approval_detail_entities(query_lower, entities, 'approval_step')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'approval_step_count'
            else:
                intent = 'approval_step_list'
        elif any(keyword in query_lower for keyword in ['审批类型', '流程类型']):
            self._extract_approval_detail_entities(query_lower, entities, 'approval_type')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'approval_type_count'
            else:
                intent = 'approval_type_list'
        elif any(keyword in query_lower for keyword in ['审批记录', '流程记录', '审批历史', '流转记录']):
            self._extract_approval_detail_entities(query_lower, entities, 'approval_record')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'approval_record_count'
            else:
                intent = 'approval_record_list'
        elif any(keyword in query_lower for keyword in ['审批流', '审批流程', '流程配置', '流程模板']):
            self._extract_approval_detail_entities(query_lower, entities, 'approval_flow')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'approval_flow_count'
            else:
                intent = 'approval_flow_list'
        elif '审批' in query_lower or '流程' in query_lower:
            if any(keyword in query_lower for keyword in ['我发起的', '我提交的', '我的审批', '我发起但未结束的', '我发起但是未结束的']):
                entities['scope'] = 'created_by_me'
            if any(keyword in query_lower for keyword in ['未结束', '进行中', '处理中', '还没结束']):
                entities['status'] = 'ongoing'
            elif '已通过' in query_lower:
                entities['status'] = 'approved'
            elif '已拒绝' in query_lower or '已驳回' in query_lower:
                entities['status'] = 'rejected'
            elif '已取消' in query_lower or '已撤回' in query_lower:
                entities['status'] = 'cancelled'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'approval_count'
            else:
                intent = 'approval_list'
        elif '消息' in query_lower or '站内信' in query_lower or '通知消息' in query_lower:
            if '未读' in query_lower:
                entities['status'] = 'unread'
            elif '已读' in query_lower:
                entities['status'] = 'read'
            elif '标星' in query_lower or '收藏' in query_lower:
                entities['status'] = 'starred'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'message_count'
            else:
                intent = 'message_list'
        elif any(keyword in query_lower for keyword in ['公告', '通知公告', '公司通知', '系统通知', '紧急通知']):
            self._extract_notice_entities(query_lower, entities)
            if '已发布' in query_lower:
                entities['status'] = 'published'
            elif '未发布' in query_lower or '草稿' in query_lower:
                entities['status'] = 'draft'
            elif '置顶' in query_lower:
                entities['status'] = 'top'
            if any(keyword in query_lower for keyword in ['最近', '近期']):
                entities['time_range'] = 'recent'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'notice_count'
            else:
                intent = 'notice_list'
        elif ('工作记录' in query_lower or '工作日志' in query_lower or '履职记录' in query_lower):
            self._extract_work_record_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'work_record_count'
            else:
                intent = 'work_record_list'
        elif any(keyword in query_lower for keyword in ['会议室预订', '会议室预约', '会议预订', '会议预约']):
            self._extract_meeting_reservation_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'meeting_reservation_count'
            else:
                intent = 'meeting_reservation_list'
        elif '会议室' in query_lower:
            self._extract_meeting_room_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'meeting_room_count'
            else:
                intent = 'meeting_room_list'
        elif '会议纪要' in query_lower:
            if any(keyword in query_lower for keyword in owned_scope_keywords):
                entities['scope'] = 'owned_by_me'
            if '今天' in query_lower:
                entities['time_range'] = 'today'
            elif any(keyword in query_lower for keyword in ['本周', '这周']):
                entities['time_range'] = 'this_week'
            elif any(keyword in query_lower for keyword in ['上周', '上一周']):
                entities['time_range'] = 'last_week'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'meeting_minutes_count'
            else:
                intent = 'meeting_minutes_list'
        elif '会议' in query_lower:
            if '今天' in query_lower:
                entities['time_range'] = 'today'
            elif any(keyword in query_lower for keyword in ['本周', '这周']):
                entities['time_range'] = 'this_week'
            elif any(keyword in query_lower for keyword in ['上周', '上一周']):
                entities['time_range'] = 'last_week'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'meeting_count'
            else:
                intent = 'meeting_list'
        elif any(keyword in query_lower for keyword in ['资产报修', '资产维修记录', '报修记录']):
            self._extract_asset_repair_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'asset_repair_count'
            else:
                intent = 'asset_repair_list'
        elif any(keyword in query_lower for keyword in ['车辆维修记录', '车辆保养记录', '维修保养记录']):
            self._extract_vehicle_maintenance_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'vehicle_maintenance_count'
            else:
                intent = 'vehicle_maintenance_list'
        elif any(keyword in query_lower for keyword in ['车辆费用', '车辆保险费', '车辆燃油费', '停车费', '过路费', '车辆罚款']):
            self._extract_vehicle_fee_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'vehicle_fee_count'
            else:
                intent = 'vehicle_fee_list'
        elif any(keyword in query_lower for keyword in ['车辆油耗', '加油记录', '油耗记录']):
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'vehicle_oil_count'
            else:
                intent = 'vehicle_oil_list'
        elif any(keyword in query_lower for keyword in ['固定资产', '资产台账', '资产管理']):
            self._extract_asset_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'asset_count'
            else:
                intent = 'asset_list'
        elif any(keyword in query_lower for keyword in ['车辆', '车牌', '用车']):
            self._extract_vehicle_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'vehicle_count'
            else:
                intent = 'vehicle_list'
        elif any(keyword in query_lower for keyword in ['用章申请', '盖章申请', '印章申请']):
            self._extract_seal_application_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'seal_application_count'
            else:
                intent = 'seal_application_list'
        elif any(keyword in query_lower for keyword in ['印章', '公章', '专用章', '法人章']):
            self._extract_seal_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'seal_count'
            else:
                intent = 'seal_list'
        elif (
                '日程' in query_lower or
                '排期' in query_lower or
                ('安排' in query_lower and not any(keyword in query_lower for keyword in ['会议', '审批', '流程', '通知公告']))
        ):
            if '今天' in query_lower:
                entities['time_range'] = 'today'
            elif any(keyword in query_lower for keyword in ['本周', '这周']):
                entities['time_range'] = 'this_week'
            if '外勤' in query_lower:
                entities['labor_type'] = 2
            elif '案头' in query_lower or '办公室' in query_lower:
                entities['labor_type'] = 1
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'schedule_count'
            else:
                intent = 'schedule_list'
        elif any(keyword in query_lower for keyword in ['奖罚', '奖惩', '奖励记录', '处罚记录']):
            self._extract_reward_punishment_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'reward_punishment_count'
            else:
                intent = 'reward_punishment_list'
        elif any(keyword in query_lower for keyword in ['员工关怀', '关怀记录', '生日关怀', '节日关怀']):
            self._extract_employee_care_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'employee_care_count'
            else:
                intent = 'employee_care_list'
        elif any(keyword in query_lower for keyword in ['工序集', '工序组合', '工序套']):
            self._extract_production_detail_entities(query_lower, entities, 'procedureset')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'procedureset_count'
            else:
                intent = 'procedureset_list'
        elif any(keyword in query_lower for keyword in ['bom', '物料清单', 'bom清单']):
            self._extract_production_detail_entities(query_lower, entities, 'bom')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'bom_count'
            else:
                intent = 'bom_list'
        elif any(keyword in query_lower for keyword in ['工艺路线', '生产路线', '路线模板']):
            self._extract_production_detail_entities(query_lower, entities, 'process')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'process_count'
            else:
                intent = 'process_list'
        elif any(keyword in query_lower for keyword in ['质量检查', '质检记录', '质量管理']):
            self._extract_production_detail_entities(query_lower, entities, 'quality_check')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'quality_check_count'
            else:
                intent = 'quality_check_list'
        elif any(keyword in query_lower for keyword in ['数据采集', '采集记录', '采集数据']):
            self._extract_production_detail_entities(query_lower, entities, 'datacollection')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'datacollection_count'
            else:
                intent = 'datacollection_list'
        elif any(keyword in query_lower for keyword in ['ai模型配置', '模型配置', '可用ai模型', '可用模型']):
            self._extract_ai_center_entities(query_lower, entities, 'ai_model_config')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'ai_model_config_count'
            else:
                intent = 'ai_model_config_list'
        elif any(keyword in query_lower for keyword in ['知识库', 'ai知识库']):
            self._extract_ai_center_entities(query_lower, entities, 'ai_knowledge_base')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'ai_knowledge_base_count'
            else:
                intent = 'ai_knowledge_base_list'
        elif any(keyword in query_lower for keyword in ['ai任务', '智能任务']):
            self._extract_ai_center_entities(query_lower, entities, 'ai_task')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'ai_task_count'
            else:
                intent = 'ai_task_list'
        elif any(keyword in query_lower for keyword in ['ai工作流', '智能工作流', '工作流']):
            self._extract_ai_center_entities(query_lower, entities, 'ai_workflow')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'ai_workflow_count'
            else:
                intent = 'ai_workflow_list'
        elif any(keyword in query_lower for keyword in ['需求预测', '预测计划', '备料评审']):
            self._extract_supply_chain_entities(query_lower, entities, 'forecast')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'supply_chain_forecast_count'
            else:
                intent = 'supply_chain_forecast_list'
        elif any(keyword in query_lower for keyword in ['委外发料', '委外发料单', '齐套']):
            self._extract_supply_chain_entities(query_lower, entities, 'outsource')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'supply_chain_outsource_count'
            else:
                intent = 'supply_chain_outsource_list'
        elif any(keyword in query_lower for keyword in ['pr审核', 'pr审查', 'pr复核', 'pr智能审核', '采购申请审核']):
            self._extract_supply_chain_entities(query_lower, entities, 'pr_review')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'supply_chain_pr_review_count'
            else:
                intent = 'supply_chain_pr_review_list'
        elif any(keyword in query_lower for keyword in ['单价复核', '核价', '价格复核', '报价复核']):
            self._extract_supply_chain_entities(query_lower, entities, 'price_review')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'supply_chain_price_review_count'
            else:
                intent = 'supply_chain_price_review_list'
        elif any(keyword in query_lower for keyword in ['打样申请', '打样', '样品申请', '样品']):
            self._extract_supply_chain_entities(query_lower, entities, 'sample')
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'supply_chain_sample_count'
            else:
                intent = 'supply_chain_sample_list'
        # 个人任务相关意图（优先于通用任务）
        elif '个人任务' in query_lower or '我的待办' in query_lower or ('待办' in query_lower and '审批' not in query_lower and '流程' not in query_lower):
            has_explicit_personal_scope = '个人' in query_lower or '我的' in query_lower
            if has_explicit_personal_scope:
                if any(keyword in query_lower for keyword in ['已完成', '完成的', '完成态']):
                    entities['status'] = 'completed'
                elif any(keyword in query_lower for keyword in ['待办', '未完成', '待处理']):
                    entities['status'] = 'todo'
                elif '进行中' in query_lower:
                    entities['status'] = 'in_progress'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'personal_task_count'
            else:
                intent = 'personal_task_list'

        elif ('任务' in query_lower or '待办' in query_lower) and '生产' not in query_lower:
            if any(keyword in query_lower for keyword in owned_scope_keywords):
                entities['scope'] = 'owned_by_me'
            if any(keyword in query_lower for keyword in ['已完成', '完成的', '完成态']):
                entities['status'] = 'completed'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'task_count'
            else:
                intent = 'task_list'

        # 个人笔记相关意图
        elif '个人笔记' in query_lower or '我的笔记' in query_lower or ('笔记' in query_lower and '项目' not in query_lower and '会议' not in query_lower):
            if '重要' in query_lower:
                entities['is_important'] = True
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'personal_note_count'
            else:
                intent = 'personal_note_list'

        # 个人通讯录相关意图
        elif '个人通讯录' in query_lower or '我的联系人' in query_lower or '私人通讯录' in query_lower or '私人联系人' in query_lower:
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'personal_contact_count'
            else:
                intent = 'personal_contact_list'


            # 企业信息相关意图
        elif (('企业' in query_lower or '公司' in query_lower) and
              not any(kw in query_lower for kw in ['客户', '订单', '项目', '合同', '产品', '供应商'])):
            if ('数量' in query_lower or '几个' in query_lower or '几家' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'enterprise_count'
            else:
                intent = 'enterprise_list'

        # 岗位职称相关意图
        elif ('岗位' in query_lower or '职称' in query_lower or '职位' in query_lower) and '招聘' not in query_lower:
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'position_count'
            else:
                intent = 'position_list'

        # 工作汇报相关意图
        elif '工作汇报' in query_lower or '工作报告' in query_lower or ('工作总结' in query_lower and '项目' not in query_lower):
            self._extract_work_report_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'work_report_count'
            else:
                intent = 'work_report_list'
        elif ('日报' in query_lower or '周报' in query_lower or '月报' in query_lower) and '项目' not in query_lower:
            self._extract_work_report_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'work_report_count'
            else:
                intent = 'work_report_list'

        elif any(keyword in query_lower for keyword in ['订单财务记录', '订单财务', '订单回款记录', '订单付款记录']):
            if '待付款' in query_lower:
                entities['status'] = 'pending'
            elif '部分付款' in query_lower:
                entities['status'] = 'partial'
            elif '已付款' in query_lower or '已付' in query_lower:
                entities['status'] = 'paid'
            elif '逾期' in query_lower:
                entities['status'] = 'overdue'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'finance_order_record_count'
            else:
                intent = 'finance_order_record_list'

            # 订单相关意图（优先于客户相关意图，因为订单查询可能包含客户名称）
        elif '订单' in query_lower:
            customer_name = self._extract_customer_name_from_order_query(query_lower)
            if customer_name:
                entities['customer_name'] = customer_name
            self._extract_order_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                if entities.get('status') in {'completed', '已完成'}:
                    intent = 'order_count_completed'
                elif entities.get('status') in {'processing', 'in_progress'}:
                    intent = 'order_count_in_progress'
                else:
                    intent = 'order_count'
            elif ('总额' in query_lower or '金额' in query_lower or '订单额' in query_lower):
                # 检查是否有时间范围
                if '上个月' in query_lower or '上月' in query_lower:
                    intent = 'order_total_last_month'
                    entities['time_range'] = 'last_month'
                elif '本月' in query_lower:
                    intent = 'order_total_this_month'
                    entities['time_range'] = 'this_month'
                else:
                    intent = 'order_total'
            elif '列表' in query_lower or '有哪些' in query_lower or '列出' in query_lower or '展示' in query_lower or '查看' in query_lower:
                intent = 'order_list'
        # 处理单独的金额查询，默认查询订单总额
        elif ('总额' in query_lower or '金额' in query_lower) and not ('客户' in query_lower or '合同' in query_lower or '项目' in query_lower):
            intent = 'order_total'

        # 客户相关意图
        elif '跟进' in query_lower or '回访' in query_lower:
            self._extract_followup_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'followup_count'
            else:
                intent = 'followup_list'

        elif '客户' in query_lower:
            if '对接人' in query_lower or '联系人' in query_lower:
                if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                    intent = 'contact_count'
                else:
                    intent = 'contact_list'
                return intent, entities
            if any(keyword in query_lower for keyword in owned_scope_keywords):
                entities['scope'] = 'owned_by_me'
            # 先检查是否是数量查询，优先级高于客户名称查询
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                # 检查是否有状态筛选
                if '成交' in query_lower or '签约' in query_lower:
                    intent = 'customer_count_deal'
                    entities['status'] = '成交'
                elif '潜在' in query_lower:
                    intent = 'customer_count_potential'
                    entities['status'] = '潜在'
                else:
                    intent = 'customer_count'
            # 再检查是否是列表查询
            elif '列表' in query_lower or '有哪些' in query_lower or '列出' in query_lower or '展示' in query_lower or '查看' in query_lower:
                # 检查是否有状态筛选
                if '成交' in query_lower or '签约' in query_lower:
                    intent = 'customer_list_deal'
                    entities['status'] = '成交'
                elif '潜在' in query_lower:
                    intent = 'customer_list_potential'
                    entities['status'] = '潜在'
                else:
                    intent = 'customer_list'
            # 再检查是否是成交客户查询
            elif '成交' in query_lower or '签约' in query_lower:
                # 检查是否有时间范围
                if '上个月' in query_lower or '上月' in query_lower:
                    intent = 'customer_deal_last_month'
                    entities['time_range'] = 'last_month'
                elif '本月' in query_lower:
                    intent = 'customer_deal_this_month'
                    entities['time_range'] = 'this_month'
            # 最后检查是否是客户详情查询
            else:
                # 提取客户名称
                import re
                customer_name_pattern = r'[\u4e00-\u9fa5]{2,}'  # 至少2个中文字符
                customer_name_matches = re.findall(
                    customer_name_pattern, query_lower)
                customer_name = None
                if customer_name_matches:
                    # 尝试找到最可能是客户名称的匹配项
                    exclude_words = [
                        '客户',
                        '订单',
                        '合同',
                        '项目',
                        '发票',
                        '查询',
                        '列出',
                        '展示',
                        '查看',
                        '数量',
                        '有多少',
                        '几个',
                        '统计',
                        '关联',
                        '所有',
                        '的',
                        '我',
                        '有',
                        '几',
                        '个',
                        '多少',
                        '我有',
                        '有几',
                        '几个',
                        '多少个',
                        '我有几个',
                        '我有多少',
                        '有多少']
                    for match in customer_name_matches:
                        if match not in exclude_words:
                            customer_name = match
                            entities['customer_name'] = customer_name
                            break

                if customer_name:
                    # 按客户名称查询意图
                    intent = 'customer_detail'

        # 合同相关意图
        elif '合同' in query_lower:
            self._extract_contract_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                if entities.get('status') == 'effective':
                    intent = 'contract_count_effective'
                elif entities.get('status') == 'expired':
                    intent = 'contract_count_expired'
                else:
                    intent = 'contract_count'
            elif '列表' in query_lower or '有哪些' in query_lower or '列出' in query_lower or '展示' in query_lower or '查看' in query_lower:
                intent = 'contract_list'
            elif '金额' in query_lower or '总额' in query_lower:
                intent = 'contract_total'

        elif any(keyword in query_lower for keyword in ['项目阶段', '阶段配置', '阶段列表', '阶段管理']):
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'project_stage_count'
            else:
                intent = 'project_stage_list'
        elif any(keyword in query_lower for keyword in ['项目分类', '分类配置', '分类列表', '分类管理']):
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'project_category_count'
            else:
                intent = 'project_category_list'
        elif any(keyword in query_lower for keyword in ['工作类型', '工作类别', '类型配置', '工时类型']):
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'work_type_count'
            else:
                intent = 'work_type_list'

        # 项目相关意图
        elif '项目文档' in query_lower or ('项目' in query_lower and '文档' in query_lower):
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'project_document_count'
            else:
                intent = 'project_document_list'
        elif '项目' in query_lower:
            if any(keyword in query_lower for keyword in owned_scope_keywords):
                entities['scope'] = 'owned_by_me'
            self._extract_project_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                if entities.get('status') in {'in_progress', '进行中'}:
                    intent = 'project_count_in_progress'
                elif entities.get('status') in {'completed', '已完成'}:
                    intent = 'project_count_completed'
                elif entities.get('status') == 'paused':
                    intent = 'project_count_paused'
                else:
                    intent = 'project_count'
            elif '进度' in query_lower or '完成率' in query_lower:
                intent = 'project_progress'
            elif '列表' in query_lower or '有哪些' in query_lower or '列出' in query_lower or '展示' in query_lower or '查看' in query_lower or '看' in query_lower or '查' in query_lower:
                if entities.get('status') in {'in_progress', '进行中'}:
                    intent = 'project_list_in_progress'
                elif entities.get('status') in {'completed', '已完成'}:
                    intent = 'project_list_completed'
                else:
                    intent = 'project_list'

        # 发票相关意图
        elif '发票' in query_lower:
            self._extract_finance_invoice_entities(query_lower, entities)
            if entities.get('enter_status'):
                intent = 'finance_invoice_count' if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower) else 'finance_invoice_list'
            elif any(keyword in query_lower for keyword in ['未开票', '已开票', '已作废']):
                if '未开票' in query_lower:
                    entities['status'] = 'unissued'
                    intent = 'finance_invoice_count' if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower) else 'finance_invoice_list'
                elif '已开票' in query_lower:
                    entities['status'] = 'issued'
                    intent = 'finance_invoice_count' if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower) else 'finance_invoice_list'
                elif '已作废' in query_lower:
                    entities['status'] = 'void'
                    intent = 'finance_invoice_count' if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower) else 'finance_invoice_list'
            elif ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                # 检查是否有状态筛选
                if '已开具' in query_lower:
                    intent = 'invoice_count_issued'
                    entities['status'] = '已开具'
                elif '未开具' in query_lower:
                    intent = 'invoice_count_unissued'
                    entities['status'] = '未开具'
                else:
                    intent = 'invoice_count'
            elif '列表' in query_lower or '有哪些' in query_lower or '列出' in query_lower or '展示' in query_lower or '查看' in query_lower:
                intent = 'invoice_list'

        # 员工相关意图
        elif '员工' in query_lower or '人事' in query_lower:
            self._extract_employee_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                # 检查是否有状态筛选
                if entities.get('status') == 'active':
                    intent = 'employee_count_active'
                elif entities.get('status') == 'inactive':
                    intent = 'employee_count_inactive'
                else:
                    intent = 'employee_count'
            elif '列表' in query_lower or '有哪些' in query_lower:
                intent = 'employee_list'

        # 部门相关意图
        elif '部门' in query_lower:
            self._extract_enabled_status_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                intent = 'department_count'
            elif '列表' in query_lower or '有哪些' in query_lower:
                intent = 'department_list'

        elif '供应商' in query_lower:
            self._extract_enabled_status_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'supplier_count'
            else:
                intent = 'supplier_list'

        elif '资产品牌' in query_lower or '资产牌子' in query_lower:
            self._extract_enabled_status_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'asset_brand_count'
            else:
                intent = 'asset_brand_list'

        elif '产品' in query_lower or '商品' in query_lower:
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'product_count'
            else:
                intent = 'product_list'

        elif '入库' in query_lower:
            self._extract_stock_movement_entities(query_lower, entities, 'in')
            if '待入库确认' in query_lower or '待执行入库' in query_lower or '待入库' in query_lower:
                entities['status'] = 'approved'
            elif '已入库' in query_lower:
                entities['status'] = 'stocked'
            elif '待审核' in query_lower:
                entities['status'] = 'pending'
            elif '已取消' in query_lower:
                entities['status'] = 'cancelled'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'stockin_count'
            else:
                intent = 'stockin_list'

        elif '出库' in query_lower:
            self._extract_stock_movement_entities(query_lower, entities, 'out')
            if '待出库确认' in query_lower or '待执行出库' in query_lower or '待出库' in query_lower:
                entities['status'] = 'approved'
            elif '已出库' in query_lower:
                entities['status'] = 'stocked'
            elif '待审核' in query_lower:
                entities['status'] = 'pending'
            elif '已取消' in query_lower:
                entities['status'] = 'cancelled'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'stockout_count'
            else:
                intent = 'stockout_list'

        elif '仓库' in query_lower:
            self._extract_enabled_status_entities(query_lower, entities)
            self._extract_warehouse_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'warehouse_count'
            else:
                intent = 'warehouse_list'

        elif '预警' in query_lower:
            if '未处理' in query_lower or '待处理' in query_lower:
                entities['status'] = 'pending'
            elif '已处理' in query_lower:
                entities['status'] = 'processed'
            elif '已忽略' in query_lower or '忽略' in query_lower:
                entities['status'] = 'ignored'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'alert_count'
            else:
                intent = 'alert_list'

        elif '库存' in query_lower or '存货' in query_lower or '物料' in query_lower:
            self._extract_inventory_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'inventory_count'
            else:
                intent = 'inventory_list'

        elif '客户联系人' in query_lower or '对接人' in query_lower or '联系人' in query_lower:
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'contact_count'
            else:
                intent = 'contact_list'

        elif '公文分类' in query_lower or '文档分类' in query_lower:
            self._extract_enabled_status_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'document_category_count'
            else:
                intent = 'document_category_list'

        elif '资产分类' in query_lower or '资产类别' in query_lower:
            self._extract_enabled_status_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'asset_category_count'
            else:
                intent = 'asset_category_list'

        elif '公文' in query_lower or '文档' in query_lower:
            if '待发布' in query_lower:
                entities['status'] = 'approved'
            elif '已发布' in query_lower:
                entities['status'] = 'published'
            elif '草稿' in query_lower:
                entities['status'] = 'draft'
            elif '待审核' in query_lower:
                entities['status'] = 'pending'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'document_count'
            else:
                intent = 'document_list'

        elif any(keyword in query_lower for keyword in ['资金账户', '财务账户', '银行账户', '现金账户']):
            self._extract_advanced_finance_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'finance_account_count'
            else:
                intent = 'finance_account_list'

        elif any(keyword in query_lower for keyword in ['预算', '预算管理']):
            self._extract_advanced_finance_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'finance_budget_count'
            else:
                intent = 'finance_budget_list'

        elif any(keyword in query_lower for keyword in ['应收账款', '应收款', '应收']):
            self._extract_advanced_finance_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'finance_receivable_count'
            else:
                intent = 'finance_receivable_list'

        elif any(keyword in query_lower for keyword in ['应付账款', '应付款', '应付']):
            self._extract_advanced_finance_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'finance_payable_count'
            else:
                intent = 'finance_payable_list'

        elif any(keyword in query_lower for keyword in ['银行流水', '资金流水', '账户流水', '流水记录']):
            self._extract_advanced_finance_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'finance_bank_transaction_count'
            else:
                intent = 'finance_bank_transaction_list'

        # 财务相关意图
        elif '财务' in query_lower or '报销' in query_lower or '发票' in query_lower or '回款' in query_lower or '打款' in query_lower:
            self._extract_time_range_entities(query_lower, entities)
            if '报销' in query_lower:
                self._extract_finance_expense_entities(query_lower, entities)
            if '发票' in query_lower:
                self._extract_finance_invoice_entities(query_lower, entities)
            if '待打款' in query_lower:
                entities['status'] = 'pending_payment'
            elif '已打款' in query_lower:
                entities['status'] = 'paid'
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                if '报销' in query_lower:
                    intent = 'finance_expense_count'
                elif '发票' in query_lower:
                    intent = 'finance_invoice_count'
                elif '回款' in query_lower or '收入' in query_lower:
                    intent = 'finance_income_count'
                elif '订单' in query_lower:
                    intent = 'finance_order_record_count'
                else:
                    intent = 'finance_expense_count'
            elif '列表' in query_lower or '有哪些' in query_lower or '查' in query_lower or '看' in query_lower or '记录' in query_lower:
                if '报销' in query_lower:
                    intent = 'finance_expense_list'
                elif '发票' in query_lower:
                    intent = 'finance_invoice_list'
                elif '回款' in query_lower or '收入' in query_lower:
                    intent = 'finance_income_list'
                elif '订单' in query_lower:
                    intent = 'finance_order_record_list'
                else:
                    intent = 'finance_expense_list'

        elif '付款' in query_lower or '付款记录' in query_lower:
            self._extract_time_range_entities(query_lower, entities)
            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower or '统计' in query_lower):
                intent = 'payment_count'
            else:
                intent = 'payment_list'

        # 生产相关意图
        elif '生产' in query_lower or '生产计划' in query_lower or '生产任务' in query_lower or '设备' in query_lower or '工序' in query_lower:
            if '今天' in query_lower or '今日' in query_lower:
                entities['time_range'] = 'today'
            elif any(keyword in query_lower for keyword in ['本周', '这周']):
                entities['time_range'] = 'this_week'

            if '维修中' in query_lower:
                entities['status'] = 'maintenance'
            elif '停用' in query_lower:
                entities['status'] = 'disabled'
            elif '报废' in query_lower:
                entities['status'] = 'scrapped'
            elif '正常' in query_lower:
                entities['status'] = 'normal'
            elif '已暂停' in query_lower or '已挂起' in query_lower:
                entities['status'] = 'paused'
            elif '已完成' in query_lower:
                entities['status'] = 'completed'
            elif '进行中' in query_lower:
                entities['status'] = 'in_progress'
            elif '已审核' in query_lower:
                entities['status'] = 'approved'
            elif '待完成' in query_lower or '未完成' in query_lower:
                entities['status'] = 'unfinished'
            elif '待开始' in query_lower:
                entities['status'] = 'pending'

            if ('数量' in query_lower or '几个' in query_lower or '多少' in query_lower):
                if '计划' in query_lower:
                    intent = 'production_plan_count'
                elif '任务' in query_lower:
                    intent = 'production_task_count'
                elif '设备' in query_lower:
                    intent = 'production_equipment_count'
                elif '工序' in query_lower:
                    intent = 'production_procedure_count'
                else:
                    intent = 'production_plan_count'
            elif '列表' in query_lower or '有哪些' in query_lower or '查询' in query_lower or '查看' in query_lower or '查' in query_lower or '看' in query_lower:
                if '计划' in query_lower:
                    intent = 'production_plan_list'
                elif '任务' in query_lower:
                    intent = 'production_task_list'
                elif '设备' in query_lower:
                    intent = 'production_equipment_list'
                elif '工序' in query_lower:
                    intent = 'production_procedure_list'
                else:
                    intent = 'production_plan_list'

        if intent == 'contract_count' and any(keyword in query_lower for keyword in ['金额', '总额', '总和', '总金额', '签约额', '签约金额']):
            return 'contract_total', entities

        return intent, entities

    @staticmethod
    def _is_explicit_legacy_write_request(query_lower: str) -> bool:
        query_markers = (
            '查询', '查看', '查一下', '查下', '看一下', '看下', '看看', '统计',
            '多少', '几个', '有哪些', '列表', '记录', '已提交', '已审批', '已发布',
        )
        if any(marker in query_lower for marker in query_markers):
            return False

        write_markers = (
            '添加', '新增', '创建', '增加', '新建', '录入', '登记',
            '修改', '更新', '更改', '调整', '编辑', '改成', '变更为',
            '删除', '移除', '删掉', '清除',
        )
        return any(marker in query_lower for marker in write_markers)

    def _extract_customer_name_from_order_query(self, query_lower: str) -> str | None:
        direct_match = re.search(r'(.+?)的订单', query_lower)
        if direct_match:
            customer_name = direct_match.group(1).strip()
            customer_name = re.sub(r'^(查询|查下|查一下|查看|看下|看一下|列出|展示)', '', customer_name).strip()
            customer_name = re.sub(r'(有哪些|有多少|几个|数量|统计)$', '', customer_name).strip()
            if customer_name and customer_name not in {'我', '我的', '全部', '所有'}:
                return customer_name

        customer_name_matches = re.findall(r'[\u4e00-\u9fa5\w]+', query_lower)
        exclude_words = {
            '客户', '订单', '合同', '项目', '发票', '查询', '列出', '展示', '查看', '数量',
            '有多少', '几个', '统计', '关联', '所有', '的', '我', '有', '几', '个',
            '多少', '这个', '那个', '哪些', '有什么'
        }
        for match in customer_name_matches:
            if match not in exclude_words and len(match) > 1:
                return match
        return None

    def _extract_notice_entities(self, query_lower: str, entities: Dict[str, Any]) -> None:
        if any(keyword in query_lower for keyword in ['紧急通知', '紧急公告', '急件通知', '急件公告']):
            entities['notice_type'] = 'urgent'
        elif any(keyword in query_lower for keyword in ['系统通知', '系统公告', '平台通知', '平台公告']):
            entities['notice_type'] = 'system'
        elif any(keyword in query_lower for keyword in ['公司公告', '公司通知', '企业公告', '企业通知', '公司动态']):
            entities['notice_type'] = 'company'

    def _extract_order_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['待处理', '待确认']):
            entities['status'] = 'pending'
        elif '已确认' in query_lower:
            entities['status'] = 'confirmed'
        elif any(keyword in query_lower for keyword in ['处理中', '进行中']):
            entities['status'] = 'processing'
        elif '已发货' in query_lower:
            entities['status'] = 'shipped'
        elif '已交付' in query_lower:
            entities['status'] = 'delivered'
        elif '已完成' in query_lower:
            entities['status'] = 'completed'
        elif '已取消' in query_lower:
            entities['status'] = 'cancelled'

    def _extract_time_range_entities(self, query_lower, entities):
        if '今天' in query_lower or '今日' in query_lower:
            entities['time_range'] = 'today'
        elif any(keyword in query_lower for keyword in ['本周', '这周']):
            entities['time_range'] = 'this_week'
        elif any(keyword in query_lower for keyword in ['上周', '上一周']):
            entities['time_range'] = 'last_week'
        elif '本月' in query_lower or '这个月' in query_lower:
            entities['time_range'] = 'this_month'
        elif '上月' in query_lower or '上个月' in query_lower:
            entities['time_range'] = 'last_month'
        elif any(keyword in query_lower for keyword in ['最近', '近期']):
            entities['time_range'] = 'recent'

    def _extract_enabled_status_entities(self, query_lower, entities):
        if any(keyword in query_lower for keyword in ['停用', '禁用', '未启用']):
            entities['status'] = 'inactive'
        elif any(keyword in query_lower for keyword in ['启用', '可用', '正常']):
            entities['status'] = 'active'

