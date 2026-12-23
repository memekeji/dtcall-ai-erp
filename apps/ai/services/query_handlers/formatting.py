# -*- coding: utf-8 -*-
"""formatting 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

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


class FormattingMixin:
    def _format_timestamp_or_datetime(self, value, fmt):
        if hasattr(value, 'strftime'):
            return value.strftime(fmt)
        try:
            import time
            return time.strftime(fmt, time.localtime(value))
        except (TypeError, ValueError, OSError):
            return ''

    def format_result(self, result: Dict[str, Any]) -> str:
        """格式化查询结果为自然语言

        Args:
            result: 查询结果

        Returns:
            str: 格式化后的自然语言
        """
        result_type = result.get('type')
        data_type = result.get('data_type')

        data_type_names = {
            'customer': '客户',
            'contact': '联系人',
            'followup': '跟进记录',
            'order': '订单',
            'contract': '合同',
            'product': '产品',
            'service': '服务项目',
            'supplier': '供应商',
            'project': '项目',
            'task': '任务',
            'workhour': '工时记录',
            'expense': '支出',
            'income': '收入',
            'invoice': '发票',
            'payment': '付款记录',
            'warehouse': '仓库',
            'inventory': '库存',
            'stockin': '入库单',
            'stockout': '出库单',
            'alert': '库存预警',
            'approval': '审批',
            'approval_type': '审批类型',
            'approval_step': '审批步骤',
            'approval_record': '审批记录',
            'approval_flow_edge': '流程连线',
            'notice': '通知公告',
            'document': '文档',
            'document_category': '公文分类',
            'asset': '固定资产',
            'asset_category': '资产分类',
            'asset_brand': '资产品牌',
            'asset_repair': '资产报修记录',
            'vehicle': '车辆',
            'vehicle_maintenance': '车辆维修保养记录',
            'vehicle_fee': '车辆费用记录',
            'vehicle_oil': '车辆油耗记录',
            'seal': '印章',
            'seal_application': '用章申请',
            'department': '部门',
            'message': '站内消息',
            'employee': '员工',
            'finance_expense': '报销',
            'finance_invoice': '发票',
            'finance_income': '回款',
            'finance_order_record': '订单财务记录',
            'finance_account': '资金账户',
            'finance_budget': '预算',
            'finance_receivable': '应收账款',
            'finance_payable': '应付账款',
            'finance_bank_transaction': '银行流水',
            'ai_model_config': 'AI模型配置',
            'ai_knowledge_base': '知识库',
            'ai_task': 'AI任务',
            'ai_workflow': 'AI工作流',
            'supply_chain_forecast': '需求预测计划',
            'supply_chain_outsource': '委外发料单',
            'supply_chain_pr_review': 'PR审核任务',
            'supply_chain_price_review': '单价复核单',
            'supply_chain_sample': '打样申请',
            'production_plan': '生产计划',
            'production_task': '生产任务',
            'production_equipment': '生产设备',
            'production_procedure': '生产工序',
            'reward_punishment': '奖罚记录',
            'employee_care': '员工关怀',
            'procedureset': '工序集',
            'bom': 'BOM',
            'process': '工艺路线',
            'quality_check': '质量检查',
            'datacollection': '数据采集',
            'approval_flow': '审批流程',
            'approval_task': '待办审批',
            'meeting_room': '会议室',
            'meeting_reservation': '会议室预订',
            'meeting': '会议',
            'schedule': '工作日程',
            'enterprise': '企业信息',
            'position': '岗位职称',
            'work_record': '工作记录',
            'work_report': '工作汇报',
            'personal_task': '个人任务',
            'personal_note': '个人笔记',
            'personal_contact': '个人通讯录',
            'disk': '网盘文件',
            'disk_folder': '网盘文件夹',
            'disk_share': '网盘分享',
            'project_document': '项目文档',
            'project_stage': '项目阶段',
            'project_category': '项目分类',
            'work_type': '工作类型'
        }

        if result_type == 'composite':
            return self._format_composite_result(result)

        if result_type == 'count':
            value = result.get('value')
            data_type_name = data_type_names.get(data_type, data_type)
            status = result.get('status')
            if status:
                return f"您有{value}个{status}的{data_type_name}。"
            else:
                return f"您有{value}个{data_type_name}。"

        elif result_type == 'sum':
            value = result.get('value')
            field_names = {
                'amount': '总额',
                'budget': '预算总额',
                'price': '总价',
                'total_amount': '总金额',
                'cost': '成本总额'
            }
            data_type_name = data_type_names.get(data_type, data_type)
            field_name = field_names.get(
                result.get('field'), result.get(
                    'field', '金额'))
            time_range = result.get('time_range')

            if isinstance(value, (int, float)):
                value_str = f"¥{value:,.2f}"
            else:
                value_str = str(value)

            if time_range == 'last_month':
                return f"上个月{data_type_name}{field_name}为{value_str}。"
            elif time_range == 'this_month':
                return f"本月{data_type_name}{field_name}为{value_str}。"
            else:
                return f"{data_type_name}{field_name}为{value_str}。"

        elif result_type == 'list':
            items = result.get('items', [])
            total = result.get('total', 0)
            data_type_name = data_type_names.get(data_type, data_type)
            status = result.get('status')
            status_name = {
                'deal': '成交',
                'potential': '潜在',
                'pending': '待处理',
                'processing': '处理中',
                'completed': '已完成',
                'issued': '已开票',
                'draft': '草稿',
                'reviewing': '审核中',
                'effective': '已生效',
                'approved': '已通过',
                'rejected': '已拒绝',
                'cancelled': '已取消',
                'in_progress': '进行中',
                'paused': '已暂停',
            }.get(status, status)
            time_range = result.get('time_range')
            event = result.get('event')

            if not items:
                if time_range and event:
                    if event == 'deal':
                        if time_range == 'last_month':
                            return f"暂无上个月成交的{data_type_name}数据。"
                        elif time_range == 'this_month':
                            return f"暂无本月成交的{data_type_name}数据。"
                    elif event == 'progress':
                        return f"暂无{data_type_name}进度数据。"
                elif status_name:
                    return f"暂无{status_name}的{data_type_name}数据。"
                else:
                    return f"暂无{data_type_name}数据。"

            item_list = []
            for item in items:
                formatted = self._format_list_item(data_type, item, event)
                if formatted:
                    item_list.append(formatted)

            item_str = '、'.join(str(item) for item in item_list if item is not None)

            if time_range and event:
                if event == 'deal':
                    if time_range == 'last_month':
                        return f"上个月共有{total}个成交{data_type_name}，前{len(items)}个是：{item_str}。"
                    elif time_range == 'this_month':
                        return f"本月共有{total}个成交{data_type_name}，前{len(items)}个是：{item_str}。"
                elif event == 'progress':
                    return f"共有{total}个{data_type_name}，前{len(items)}个的进度信息：{item_str}。"
            elif status_name:
                return f"共有{total}个{status_name}的{data_type_name}，前{len(items)}个是：{item_str}。"
            else:
                return f"共有{total}个{data_type_name}，前{len(items)}个是：{item_str}。"

        return "查询结果无法格式化。"

    def _format_composite_result(self, result: Dict[str, Any]) -> str:
        if result.get('mode') == 'parallel':
            sections = result.get('sections') or {}
            formatted_sections = [
                self.format_result(section)
                for section in sections.values()
            ]
            return '\n'.join(section for section in formatted_sections if section)

        items = result.get('items') or []
        total = result.get('total', 0)
        if not items:
            return '没有查询到符合条件的组合数据。'

        lines = []
        for item in items:
            root = item.get('root') or {}
            root_name = root.get('name') or str(root.get('id') or '未知')
            relation_parts = []
            for resource, relation in (item.get('relations') or {}).items():
                relation_total = relation.get('total', 0)
                relation_items = relation.get('items') or []
                resource_name = self._get_resource_display_name(resource)
                previews = [
                    self._format_composite_relation_item(resource, relation_item)
                    for relation_item in relation_items[:3]
                ]
                preview_text = '、'.join(preview for preview in previews if preview)
                aggregate_parts = []
                for field, value in (relation.get('aggregates') or {}).items():
                    if field in {'amount', 'cost', 'budget'}:
                        aggregate_parts.append(f'金额合计¥{value:,.2f}')
                    elif field == 'hours':
                        aggregate_parts.append(f'工时合计{value}小时')
                    elif field == 'quantity':
                        aggregate_parts.append(f'数量合计{value}')
                aggregate_text = '，'.join(aggregate_parts)
                if preview_text:
                    suffix = f'，{aggregate_text}' if aggregate_text else ''
                    relation_parts.append(f'{resource_name}{relation_total}条{suffix}：{preview_text}')
                elif aggregate_text:
                    relation_parts.append(f'{resource_name}{relation_total}条，{aggregate_text}')
                else:
                    relation_parts.append(f'{resource_name}0条')
            lines.append(f"{root_name}：{'；'.join(relation_parts)}")
        root_resource = result.get('root_resource') or '数据'
        root_name = self._get_resource_display_name(root_resource)
        return f"共查询到{total}个{root_name}，当前展示{len(items)}个。" + '\n'.join(lines)

    @staticmethod
    def _format_composite_relation_item(resource: str, item: Dict[str, Any]) -> str:
        if resource == 'order':
            number = item.get('order_number') or str(item.get('id') or '')
            return f"{number}（¥{item.get('amount', 0):,.2f}，{item.get('status', '')}）"
        if resource == 'contract':
            number = item.get('contract_number') or item.get('name') or str(item.get('id') or '')
            return f"{number}（¥{item.get('amount', 0):,.2f}）"
        if resource == 'project':
            return f"{item.get('name', '未知')}（{item.get('status', '')}，进度{item.get('progress', 0)}%）"
        if resource == 'invoice':
            number = item.get('invoice_number') or str(item.get('id') or '')
            return f"{number}（¥{item.get('amount', 0):,.2f}，{item.get('status', '')}）"
        if resource == 'followup':
            content = str(item.get('content') or '')
            return content[:30] or str(item.get('id') or '')
        if resource == 'contact':
            return f"{item.get('name', '未知')}（{item.get('phone', '')}）"
        if resource == 'inventory':
            return f"{item.get('item_name', '未知')}（可用{item.get('available_quantity', 0)}）"
        if resource in {'stockin', 'stockout'}:
            return f"{item.get('code', item.get('id', '未知'))}（{item.get('status', '')}）"
        if resource == 'alert':
            return f"{item.get('item_name', '未知')}（{item.get('message', '')}）"
        if resource == 'project_document':
            return item.get('title', '未知')
        if resource == 'workhour':
            return f"{item.get('task_title', '未知')}（{item.get('hours', 0)}小时）"
        if resource == 'approval_record':
            return f"{item.get('step_name', '未知')}（{item.get('action', '')}）"
        if resource == 'approval_task':
            return f"{item.get('step_name', '未知')}（{item.get('status', '')}）"
        if resource == 'employee':
            return f"{item.get('name', '未知')}（{item.get('status', '')}）"
        if resource == 'finance_expense':
            return f"{item.get('code', item.get('id', '未知'))}（¥{item.get('cost', 0):,.2f}）"
        return str(item.get('name') or item.get('title') or item.get('id') or '未知')

    def _format_list_item(self, data_type: str,
                          item: Dict[str, Any], event: str = None) -> str:
        """格式化列表项为自然语言"""
        try:
            if data_type == 'customer':
                name = item.get('name', '未知')
                status = item.get('status', '')
                if status:
                    return f"{name}（{status}）"
                return name
            elif data_type == 'contact':
                name = item.get('name', '未知')
                phone = item.get('phone', '')
                if phone:
                    return f"{name}（{phone}）"
                return name
            elif data_type == 'followup':
                content = item.get('content', '')[:20]
                return f"{content}..."
            elif data_type == 'order':
                customer = item.get(
                    'customer_name', item.get(
                        'customer', '未知'))
                amount = item.get('amount', 0)
                status = item.get('status', '')
                return f"{customer}（¥{amount:,.2f}，{status}）"
            elif data_type == 'contract':
                name = item.get('name', item.get('contract_no', '未知'))
                customer = item.get('customer_name', '')
                amount = item.get('amount', 0)
                if customer:
                    return f"{name}（{customer}，¥{amount:,.2f}）"
                return f"{name}（¥{amount:,.2f}）"
            elif data_type == 'product':
                name = item.get('name', '未知')
                price = item.get('price', 0)
                stock = item.get('stock', 0)
                return f"{name}（¥{price:,.2f}，库存{stock}）"
            elif data_type == 'service':
                name = item.get('name', '未知')
                price = item.get('price', 0)
                return f"{name}（¥{price:,.2f}）"
            elif data_type == 'supplier':
                name = item.get('name', '未知')
                contact = item.get('contact', item.get('phone', ''))
                if contact:
                    return f"{name}（{contact}）"
                return name
            elif data_type == 'project':
                name = item.get('name', '未知')
                if event == 'progress':
                    progress = item.get('progress', 0)
                    return f"{name}（进度：{progress}%）"
                status = item.get('status', '')
                if status:
                    return f"{name}（{status}）"
                return name
            elif data_type == 'task':
                title = item.get('title', '未知')
                status = item.get('status', '')
                assignee = item.get('assignee', '')
                if assignee:
                    return f"{title}（{assignee}，{status}）"
                return f"{title}（{status}）"
            elif data_type == 'notice':
                title = item.get('title', '未知')
                notice_type = item.get('notice_type', '')
                if item.get('is_top'):
                    notice_type = f"置顶{notice_type}" if notice_type else '置顶'
                if notice_type:
                    return f"{title}（{notice_type}）"
                return title
            elif data_type == 'schedule':
                title = item.get('title', '未知')
                start_time = item.get('start_time', '')
                labor_type = item.get('labor_type', '')
                if start_time and labor_type:
                    return f"{title}（{start_time}，{labor_type}）"
                if start_time:
                    return f"{title}（{start_time}）"
                return title
            elif data_type == 'workhour':
                task = item.get('task', '未知')
                hours = item.get('hours', 0)
                date = item.get('date', '')
                return f"{task}（{hours}小时，{date}）"
            elif data_type == 'expense':
                title = item.get('title', item.get('name', '未知'))
                amount = item.get('amount', item.get('cost', 0))
                status = item.get('status', item.get('pay_status', ''))
                return f"{title}（¥{amount:,.2f}，{status}）"
            elif data_type == 'income':
                title = item.get('title', '未知')
                amount = item.get('amount', 0)
                customer = item.get('customer', item.get('customer_name', ''))
                if customer:
                    return f"{title}（{customer}，¥{amount:,.2f}）"
                return f"{title}（¥{amount:,.2f}）"
            elif data_type == 'invoice':
                no = item.get('invoice_no', item.get('invoice_code', '未知'))
                customer = item.get('customer_name', item.get('customer', ''))
                amount = item.get('amount', 0)
                if customer:
                    return f"{no}（{customer}，¥{amount:,.2f}）"
                return f"{no}（¥{amount:,.2f}）"
            elif data_type == 'finance_account':
                name = item.get('name', '未知')
                balance = item.get('current_balance', 0)
                status = item.get('status', '')
                return f"{name}（余额¥{balance:,.2f}，{status}）"
            elif data_type == 'finance_budget':
                name = item.get('name', '未知')
                amount = item.get('budget_amount', 0)
                used = item.get('used_amount', 0)
                return f"{name}（预算¥{amount:,.2f}，已用¥{used:,.2f}）"
            elif data_type == 'finance_receivable':
                code = item.get('code', '未知')
                amount = item.get('amount', 0)
                status = item.get('status', '')
                return f"{code}（应收¥{amount:,.2f}，{status}）"
            elif data_type == 'finance_payable':
                code = item.get('code', '未知')
                amount = item.get('amount', 0)
                status = item.get('status', '')
                return f"{code}（应付¥{amount:,.2f}，{status}）"
            elif data_type == 'finance_bank_transaction':
                no = item.get('transaction_no', '未知')
                direction = item.get('direction', '')
                amount = item.get('amount', 0)
                return f"{no}（{direction}，¥{amount:,.2f}）"
            elif data_type == 'ai_model_config':
                name = item.get('name', '未知')
                provider = item.get('provider', '')
                primary_model = item.get('primary_model', '')
                active = '启用' if item.get('is_active') else '停用'
                parts = [part for part in [provider, primary_model, active] if part]
                if parts:
                    return f"{name}（{'，'.join(parts)}）"
                return name
            elif data_type == 'ai_knowledge_base':
                name = item.get('name', '未知')
                status = item.get('status', '')
                return f"{name}（{status}）"
            elif data_type == 'ai_task':
                task_type = item.get('task_type', '未知')
                status = item.get('status', '')
                user = item.get('user', '')
                if user:
                    return f"{task_type}（{user}，{status}）"
                return f"{task_type}（{status}）"
            elif data_type == 'ai_workflow':
                name = item.get('name', '未知')
                status = item.get('status', '')
                visibility = '公开' if item.get('is_public') else '私有'
                return f"{name}（{status}，{visibility}）"
            elif data_type == 'supply_chain_forecast':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                if code:
                    return f"{name}（{code}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'supply_chain_outsource':
                code = item.get('code', '未知')
                quantity = item.get('quantity', 0)
                status = item.get('status', '')
                product = item.get('product', '')
                if product:
                    return f"{code}（{product}，数量{quantity}，{status}）"
                return f"{code}（数量{quantity}，{status}）"
            elif data_type == 'supply_chain_pr_review':
                title = item.get('title', item.get('code', '未知'))
                code = item.get('code', '')
                status = item.get('status', '')
                abnormal = '异常' if item.get('is_abnormal') else '正常'
                if code:
                    return f"{title}（{code}，{abnormal}，{status}）"
                return f"{title}（{abnormal}，{status}）"
            elif data_type == 'supply_chain_price_review':
                code = item.get('code', '未知')
                price = item.get('quoted_price', 0)
                status = item.get('status', '')
                item_name = item.get('item_name', '')
                if item_name:
                    return f"{code}（{item_name}，报价¥{price:,.4f}，{status}）"
                return f"{code}（报价¥{price:,.4f}，{status}）"
            elif data_type == 'supply_chain_sample':
                material = item.get('material_name', item.get('code', '未知'))
                code = item.get('code', '')
                quantity = item.get('quantity', 0)
                status = item.get('status', '')
                if code:
                    return f"{material}（{code}，数量{quantity}，{status}）"
                return f"{material}（数量{quantity}，{status}）"
            elif data_type == 'payment':
                no = item.get('payment_no', '未知')
                amount = item.get('amount', 0)
                method = item.get('payment_method', '')
                status = item.get('status', '')
                return f"{no}（¥{amount:,.2f}，{method}，{status}）"
            elif data_type == 'warehouse':
                name = item.get('name', '未知')
                address = item.get('address', '')
                status = item.get('status', '')
                if address:
                    return f"{name}（{address}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'inventory':
                product = item.get('product', item.get('product_name', '未知'))
                quantity = item.get('quantity', 0)
                warehouse = item.get('warehouse', '')
                if warehouse:
                    return f"{product}（{warehouse}，{quantity}）"
                return f"{product}（{quantity}）"
            elif data_type == 'stockin':
                no = item.get('stock_in_no', '未知')
                amount = item.get('total_amount', 0)
                status = item.get('status', '')
                return f"{no}（¥{amount:,.2f}，{status}）"
            elif data_type == 'stockout':
                no = item.get('stock_out_no', '未知')
                amount = item.get('total_amount', 0)
                status = item.get('status', '')
                return f"{no}（¥{amount:,.2f}，{status}）"
            elif data_type == 'alert':
                product = item.get('product', item.get('product_name', '未知'))
                alert_type = item.get('alert_type', '')
                current = item.get('current_quantity', 0)
                return f"{product}（{alert_type}，当前{current}）"
            elif data_type == 'approval':
                title = item.get('title', '未知')
                status = item.get('status', '')
                applicant = item.get('applicant', '')
                if applicant:
                    return f"{title}（{applicant}，{status}）"
                return f"{title}（{status}）"
            elif data_type == 'approval_type':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                if code:
                    return f"{name}（{code}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'approval_step':
                step_name = item.get('step_name', '未知步骤')
                flow = item.get('flow', '')
                step_type = item.get('step_type', '')
                if flow and step_type:
                    return f"{step_name}（{flow}，{step_type}）"
                if step_type:
                    return f"{step_name}（{step_type}）"
                return step_name
            elif data_type == 'approval_record':
                title = item.get('approval_title', '未知审批')
                action = item.get('action', '')
                step_name = item.get('step_name', '')
                if step_name:
                    return f"{title}（{step_name}，{action}）"
                return f"{title}（{action}）"
            elif data_type == 'approval_flow_edge':
                flow = item.get('flow', '未知流程')
                from_node = item.get('from_node', '')
                to_node = item.get('to_node', '')
                edge_type = item.get('edge_type', '')
                return f"{flow}（{from_node}->{to_node}，{edge_type}）"
            elif data_type == 'approval_flow':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                if code:
                    return f"{name}（{code}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'approval_task':
                title = item.get('title', '未知')
                status = item.get('status', '')
                handler = item.get('handler', '')
                if handler:
                    return f"{title}（{handler}，{status}）"
                return f"{title}（{status}）"
            elif data_type == 'meeting_room':
                name = item.get('name', '未知会议室')
                location = item.get('location', '')
                capacity = item.get('capacity', 0)
                status = item.get('status', '')
                if location:
                    return f"{name}（{location}，{capacity}人，{status}）"
                return f"{name}（{capacity}人，{status}）"
            elif data_type == 'meeting_reservation':
                title = item.get('title', '未知预订')
                room = item.get('meeting_room', '')
                start_time = item.get('start_time', '')
                status = item.get('status', '')
                parts = [part for part in [room, start_time, status] if part]
                if parts:
                    return f"{title}（{'，'.join(parts)}）"
                return title
            elif data_type == 'notice':
                title = item.get('title', '未知')
                publisher = item.get('publisher', '')
                date = item.get('publish_date', '')
                if publisher:
                    return f"{title}（{publisher}，{date}）"
                return f"{title}（{date}）"
            elif data_type == 'project_document':
                title = item.get('title', '未知')
                project_name = item.get('project_name', '')
                creator = item.get('creator', '')
                if project_name and creator:
                    return f"{title}（{project_name}，{creator}）"
                if project_name:
                    return f"{title}（{project_name}）"
                return title
            elif data_type in {'project_stage', 'project_category', 'work_type', 'document_category', 'asset_category', 'asset_brand'}:
                name = item.get('name', '未知')
                code = item.get('code', '')
                description = item.get('description', '')
                status = item.get('status', '')
                parts = []
                if code:
                    parts.append(code)
                if status:
                    parts.append(status)
                if description:
                    parts.append(description[:20])
                if parts:
                    return f"{name}（{'，'.join(parts)}）"
                return name
            elif data_type == 'document':
                title = item.get('title', '未知')
                size = item.get('file_size', 0)
                user = item.get('upload_user', '')
                if user:
                    return f"{title}（{user}，{size}）"
                return f"{title}（{size}）"
            elif data_type == 'asset':
                name = item.get('name', '未知')
                asset_number = item.get('asset_number', '')
                status = item.get('status', '')
                if asset_number:
                    return f"{name}（{asset_number}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'asset_repair':
                asset_name = item.get('asset_name', '未知资产')
                fault = item.get('fault_description', '')
                status = item.get('status', '')
                if fault:
                    return f"{asset_name}（{fault[:20]}，{status}）"
                return f"{asset_name}（{status}）"
            elif data_type == 'vehicle':
                license_plate = item.get('license_plate', '未知')
                brand = item.get('brand', '')
                model = item.get('model', '')
                status = item.get('status', '')
                vehicle_name = ' '.join(part for part in [brand, model] if part)
                if vehicle_name:
                    return f"{license_plate}（{vehicle_name}，{status}）"
                return f"{license_plate}（{status}）"
            elif data_type == 'vehicle_maintenance':
                license_plate = item.get('license_plate', '未知车辆')
                maintenance_type = item.get('maintenance_type', '')
                cost = item.get('cost', 0)
                description = item.get('description', '')
                if description:
                    return f"{license_plate}（{maintenance_type}，¥{cost}，{description[:20]}）"
                return f"{license_plate}（{maintenance_type}，¥{cost}）"
            elif data_type == 'vehicle_fee':
                license_plate = item.get('license_plate', '未知车辆')
                fee_type = item.get('fee_type', '')
                amount = item.get('amount', 0)
                fee_date = item.get('fee_date', '')
                if fee_date:
                    return f"{license_plate}（{fee_type}，¥{amount}，{fee_date}）"
                return f"{license_plate}（{fee_type}，¥{amount}）"
            elif data_type == 'vehicle_oil':
                license_plate = item.get('license_plate', '未知车辆')
                oil_amount = item.get('oil_amount', 0)
                oil_cost = item.get('oil_cost', 0)
                gas_station = item.get('gas_station', '')
                if gas_station:
                    return f"{license_plate}（{oil_amount}升，¥{oil_cost}，{gas_station}）"
                return f"{license_plate}（{oil_amount}升，¥{oil_cost}）"
            elif data_type == 'seal':
                name = item.get('name', '未知')
                seal_type = item.get('seal_type', '')
                status = item.get('status', '')
                if seal_type:
                    return f"{name}（{seal_type}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'seal_application':
                title = item.get('document_title', '未知')
                seal_name = item.get('seal_name', '')
                status = item.get('status', '')
                if seal_name:
                    return f"{title}（{seal_name}，{status}）"
                return f"{title}（{status}）"
            elif data_type == 'department':
                name = item.get('name', '未知')
                parent = item.get('parent', '')
                if parent:
                    return f"{name}（上级：{parent}）"
                return name
            elif data_type == 'message':
                title = item.get('title', '未知')
                sender = item.get('sender', '')
                is_read = item.get('is_read', False)
                status = '已读' if is_read else '未读'
                if sender:
                    return f"{title}（{sender}，{status}）"
                return f"{title}（{status}）"
            elif data_type == 'meeting':
                title = item.get('title', '未知')
                status = item.get('status', '')
                host = item.get('host', '')
                if host:
                    return f"{title}（{host}，{status}）"
                return f"{title}（{status}）"
            elif data_type == 'employee':
                name = item.get('name', '未知')
                dept = item.get('department', '')
                position = item.get('position', '')
                if dept and position:
                    return f"{name}（{dept}，{position}）"
                elif dept:
                    return f"{name}（{dept}）"
                return name
            elif data_type == 'production_plan':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                if code:
                    return f"{name}（{code}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'production_task':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                rate = item.get('completion_rate', 0)
                if code:
                    return f"{name}（{code}，{status}，完成率{rate}%）"
                return f"{name}（{status}，完成率{rate}%）"
            elif data_type == 'production_equipment':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                if code:
                    return f"{name}（{code}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'production_procedure':
                name = item.get('name', '未知')
                code = item.get('code', '')
                time = item.get('standard_time', 0)
                if code:
                    return f"{name}（{code}，标准工时{time}小时）"
                return f"{name}（标准工时{time}小时）"
            elif data_type == 'reward_punishment':
                title = item.get('title', '未知')
                record_type = item.get('type', '')
                employee = item.get('employee', '')
                if employee:
                    return f"{title}（{employee}，{record_type}）"
                return f"{title}（{record_type}）"
            elif data_type == 'employee_care':
                title = item.get('title', '未知')
                care_type = item.get('care_type', '')
                employee = item.get('employee', '')
                if employee:
                    return f"{title}（{employee}，{care_type}）"
                return f"{title}（{care_type}）"
            elif data_type == 'procedureset':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                if code:
                    return f"{name}（{code}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'bom':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                if code:
                    return f"{name}（{code}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'process':
                name = item.get('name', '未知')
                code = item.get('code', '')
                status = item.get('status', '')
                if code:
                    return f"{name}（{code}，{status}）"
                return f"{name}（{status}）"
            elif data_type == 'quality_check':
                task = item.get('task', '未知任务')
                result = item.get('result', '')
                return f"{task}（{result}）"
            elif data_type == 'datacollection':
                parameter = item.get('parameter_name', '未知参数')
                value = item.get('parameter_value', '')
                unit = item.get('unit', '')
                status = item.get('status', '')
                return f"{parameter}（{value}{unit}，{status}）"
            elif data_type == 'disk':
                name = item.get('name', '未知')
                folder = item.get('folder', '')
                owner = item.get('owner', '')
                if folder and owner:
                    return f"{name}（{folder}，{owner}）"
                if folder:
                    return f"{name}（{folder}）"
                return name
            elif data_type == 'disk_folder':
                name = item.get('name', '未知')
                owner = item.get('owner', '')
                folder = item.get('folder', '')
                if folder and owner:
                    return f"{name}（上级：{folder}，{owner}）"
                if owner:
                    return f"{name}（{owner}）"
                return name
            elif data_type == 'disk_share':
                name = item.get('name', '未知')
                permission_type = item.get('permission_type', '')
                share_type = item.get('share_type', '')
                if permission_type:
                    return f"{name}（{share_type}，{permission_type}）"
                return f"{name}（{share_type}）"
            elif data_type == 'enterprise':
                name = item.get('name', item.get('title', '未知'))
                city = item.get('city', '')
                if city:
                    return f"{name}（{city}）"
                return name
            elif data_type == 'position':
                name = item.get('name', item.get('title', '未知'))
                desc = item.get('description', '')
                if desc:
                    return f"{name}（{desc}）"
                return name
            elif data_type == 'work_record':
                title = item.get('title', '未知')
                work_type = item.get('work_type', '')
                work_date = item.get('work_date', '')
                if work_date:
                    return f"{title}（{work_date}，{work_type}）"
                return f"{title}（{work_type}）"
            elif data_type == 'personal_task':
                title = item.get('title', '未知')
                status = item.get('status', '')
                due_date = item.get('due_date', '')
                if due_date:
                    return f"{title}（{status}，截止：{due_date}）"
                return f"{title}（{status}）"
            elif data_type == 'personal_note':
                title = item.get('title', '未知')
                category = item.get('category', '')
                important = '★' if item.get('is_important') else ''
                if important:
                    return f"{important} {title}（{category}）"
                return f"{title}（{category}）"
            elif data_type == 'personal_contact':
                name = item.get('name', '未知')
                company = item.get('company', '')
                phone = item.get('phone', '')
                if company:
                    return f"{name}（{company}，{phone}）"
                return f"{name}（{phone}）"
            elif data_type == 'work_report':
                title = item.get('title', '未知')
                report_type = item.get('report_type', '')
                submitted = '已提交' if item.get('is_submitted') else '草稿'
                return f"{title}（{report_type}，{submitted}）"
            else:
                return item.get(
                    'name', item.get(
                        'title', item.get(
                            'id', '未知')))
        except Exception as e:
            logger.warning(f"格式化列表项失败: {e}")
            return str(item.get('name', item.get('id', '未知')))

