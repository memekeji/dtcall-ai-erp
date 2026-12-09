from __future__ import annotations

from functools import lru_cache
import re
from typing import Any


class ProjectMCPService:
    """项目级 MCP 能力目录服务。"""

    READ_ONLY_RESOURCES = {'ai_task', 'approval_flow_edge', 'approval_record'}
    RELATED_QUERY_RESOURCES = {
        'customer': {'order', 'contract', 'project', 'invoice', 'followup', 'contact'},
        'warehouse': {'inventory', 'stockin', 'stockout', 'alert'},
        'project': {'project_document', 'workhour', 'contract'},
        'approval': {'approval_record', 'approval_task'},
        'department': {'employee', 'finance_expense'},
    }

    RESOURCE_METADATA = {
        'customer': {'label': '客户', 'module': '客户管理', 'aliases': ['客户', '客资', '线索']},
        'sales_task': {'label': '客户跟进任务', 'module': '客户管理', 'aliases': ['客户跟进任务', '销售任务']},
        'order': {'label': '客户订单', 'module': '客户管理', 'aliases': ['订单', '销售单', '成交订单']},
        'contract': {'label': '合同', 'module': '合同管理', 'aliases': ['合同', '协议', '签约']},
        'project': {'label': '项目', 'module': '项目管理', 'aliases': ['项目', '交付项目']},
        'invoice': {'label': '发票', 'module': '财务管理', 'aliases': ['发票', '开票']},
        'finance_expense': {'label': '报销单', 'module': '财务管理', 'aliases': ['报销', '费用', '报销单']},
        'finance_invoice': {'label': '开票申请', 'module': '财务管理', 'aliases': ['开票申请', '财务发票']},
        'finance_income': {'label': '回款', 'module': '财务管理', 'aliases': ['回款', '收入', '收款记录', '到账记录']},
        'finance_order_record': {'label': '订单财务记录', 'module': '财务管理', 'aliases': ['订单财务', '财务记录']},
        'finance_account': {'label': '资金账户', 'module': '财务管理', 'aliases': ['资金账户', '银行账户', '账户余额']},
        'finance_budget': {'label': '预算', 'module': '财务管理', 'aliases': ['预算', '预算管理']},
        'finance_receivable': {'label': '应收账款', 'module': '财务管理', 'aliases': ['应收', '应收款', '应收账款', '收款状态']},
        'finance_payable': {'label': '应付账款', 'module': '财务管理', 'aliases': ['应付', '应付款', '应付账款']},
        'finance_bank_transaction': {'label': '银行流水', 'module': '财务管理', 'aliases': ['银行流水', '银行交易', '账户流水']},
        'supplier': {'label': '供应商', 'module': '合同管理', 'aliases': ['供应商']},
        'product': {'label': '产品', 'module': '合同管理', 'aliases': ['产品', '商品']},
        'inventory': {'label': '库存', 'module': '库存管理', 'aliases': ['库存', '物料', '存货']},
        'warehouse': {'label': '仓库', 'module': '库存管理', 'aliases': ['仓库']},
        'stockin': {'label': '入库单', 'module': '库存管理', 'aliases': ['入库']},
        'stockout': {'label': '出库单', 'module': '库存管理', 'aliases': ['出库']},
        'alert': {'label': '库存预警', 'module': '库存管理', 'aliases': ['预警', '库存预警']},
        'approval': {'label': '审批单', 'module': '审批管理', 'aliases': ['审批', '流程', '申请单']},
        'approval_type': {'label': '审批类型', 'module': '审批管理', 'aliases': ['审批类型', '流程类型']},
        'approval_step': {'label': '审批步骤', 'module': '审批管理', 'aliases': ['审批步骤', '流程步骤', '审批节点']},
        'approval_record': {'label': '审批记录', 'module': '审批管理', 'aliases': ['审批记录', '流程记录', '流转记录']},
        'approval_flow_edge': {'label': '流程连线', 'module': '审批管理', 'aliases': ['流程连线', '审批连线', '节点连线']},
        'approval_flow': {'label': '审批流程', 'module': '审批管理', 'aliases': ['审批流程', '审批流']},
        'approval_task': {'label': '待办审批', 'module': '审批管理', 'aliases': ['待审批', '待办审批', '待审批流程']},
        'task': {'label': '任务', 'module': '任务管理', 'aliases': ['任务', '待办任务']},
        'workhour': {'label': '工时', 'module': '任务管理', 'aliases': ['工时']},
        'message': {'label': '站内消息', 'module': '消息中心', 'aliases': ['消息', '站内信']},
        'notice': {'label': '公告', 'module': '办公管理', 'aliases': ['公告', '通知公告']},
        'contact': {'label': '联系人', 'module': '客户管理', 'aliases': ['联系人', '客户联系人', '对接人']},
        'project_document': {'label': '项目文档', 'module': '项目管理', 'aliases': ['项目文档', '项目资料', '项目文件']},
        'project_stage': {'label': '项目阶段', 'module': '项目管理', 'aliases': ['项目阶段']},
        'project_category': {'label': '项目分类', 'module': '项目管理', 'aliases': ['项目分类']},
        'work_type': {'label': '工作类型', 'module': '项目管理', 'aliases': ['工作类型']},
        'document': {'label': '公文', 'module': '公文管理', 'aliases': ['公文', '文档']},
        'payment': {'label': '付款单', 'module': '财务管理', 'aliases': ['付款', '打款']},
        'meeting_minutes': {'label': '会议纪要', 'module': '办公管理', 'aliases': ['会议纪要', '纪要', '会议记录']},
        'meeting': {'label': '会议', 'module': '办公管理', 'aliases': ['会议']},
        'schedule': {'label': '日程', 'module': '个人办公', 'aliases': ['日程', '排期', '安排']},
        'disk': {'label': '网盘文件', 'module': '企业网盘', 'aliases': ['网盘文件', '文件', '资料', '附件']},
        'disk_folder': {'label': '网盘文件夹', 'module': '企业网盘', 'aliases': ['文件夹', '网盘文件夹']},
        'disk_share': {'label': '网盘分享', 'module': '企业网盘', 'aliases': ['分享链接', '共享链接', '网盘分享']},
        'enterprise': {'label': '企业信息', 'module': '企业信息', 'aliases': ['企业信息', '公司信息']},
        'position': {'label': '岗位', 'module': '人事管理', 'aliases': ['岗位', '职位']},
        'work_record': {'label': '工作记录', 'module': '个人办公', 'aliases': ['工作记录', '工作日志']},
        'work_report': {'label': '工作汇报', 'module': '个人办公', 'aliases': ['工作汇报', '周报', '日报', '月报']},
        'production_plan': {'label': '生产计划', 'module': '生产管理', 'aliases': ['生产计划', '排产计划']},
        'production_task': {'label': '生产任务', 'module': '生产管理', 'aliases': ['生产任务', '生产工单', '派工单']},
        'production_equipment': {'label': '生产设备', 'module': '生产管理', 'aliases': ['设备', '生产设备', '机台', '机器设备']},
        'production_procedure': {'label': '工序', 'module': '生产管理', 'aliases': ['工序', '生产工序', '工艺工序']},
        'procedureset': {'label': '工序集', 'module': '生产管理', 'aliases': ['工序集', '工序组合', '工序套']},
        'bom': {'label': 'BOM', 'module': '生产管理', 'aliases': ['BOM', 'bom', '物料清单', 'BOM清单']},
        'process': {'label': '工艺路线', 'module': '生产管理', 'aliases': ['工艺路线', '生产路线', '路线模板']},
        'quality_check': {'label': '质量检查', 'module': '生产管理', 'aliases': ['质量检查', '质检记录', '质量管理']},
        'datacollection': {'label': '数据采集', 'module': '生产管理', 'aliases': ['数据采集', '采集记录', '采集数据']},
        'reward_punishment': {'label': '奖罚记录', 'module': '人事管理', 'aliases': ['奖罚', '奖惩', '奖励记录', '处罚记录']},
        'employee_care': {'label': '员工关怀', 'module': '人事管理', 'aliases': ['员工关怀', '关怀记录', '生日关怀', '节日关怀']},
        'employee': {'label': '员工', 'module': '人事管理', 'aliases': ['员工', '人员']},
        'department': {'label': '部门', 'module': '组织管理', 'aliases': ['部门', '组织架构']},
        'followup': {'label': '跟进记录', 'module': '客户管理', 'aliases': ['跟进', '跟进记录', '回访']},
        'personal_task': {'label': '个人任务', 'module': '个人办公', 'aliases': ['个人任务', '我的待办']},
        'personal_note': {'label': '个人笔记', 'module': '个人办公', 'aliases': ['个人笔记', '笔记']},
        'personal_contact': {'label': '个人联系人', 'module': '个人办公', 'aliases': ['个人联系人', '私人通讯录', '我的联系人', '私人联系人']},
        'ai_model_config': {'label': 'AI模型配置', 'module': 'AI智能中心', 'aliases': ['AI模型配置', '模型配置', '模型列表']},
        'ai_knowledge_base': {'label': '知识库', 'module': 'AI智能中心', 'aliases': ['知识库', '知识库列表']},
        'ai_task': {'label': 'AI任务', 'module': 'AI智能中心', 'aliases': ['AI任务', '智能任务']},
        'ai_workflow': {'label': 'AI工作流', 'module': 'AI智能中心', 'aliases': ['AI工作流', '工作流']},
        'supply_chain_forecast': {'label': '需求预测计划', 'module': '供应链管理', 'aliases': ['需求预测', '预测计划', '备料预测']},
        'supply_chain_outsource': {'label': '委外发料单', 'module': '供应链管理', 'aliases': ['委外发料', '委外单', '委外发料单']},
        'supply_chain_pr_review': {'label': 'PR审核任务', 'module': '供应链管理', 'aliases': ['PR审核', 'PR复核', '采购申请审核']},
        'supply_chain_price_review': {'label': '单价复核单', 'module': '供应链管理', 'aliases': ['单价复核', '价格复核', '询价复核']},
        'supply_chain_sample': {'label': '打样申请', 'module': '供应链管理', 'aliases': ['打样', '打样申请', '样品申请']},
        'document_category': {'label': '公文分类', 'module': '办公管理', 'aliases': ['公文分类']},
        'asset': {'label': '固定资产', 'module': '办公管理', 'aliases': ['资产', '固定资产']},
        'asset_category': {'label': '资产分类', 'module': '办公管理', 'aliases': ['资产分类']},
        'asset_brand': {'label': '资产品牌', 'module': '办公管理', 'aliases': ['资产品牌']},
        'asset_repair': {'label': '资产维修', 'module': '办公管理', 'aliases': ['资产维修']},
        'vehicle': {'label': '车辆', 'module': '办公管理', 'aliases': ['车辆']},
        'vehicle_maintenance': {'label': '车辆维保', 'module': '办公管理', 'aliases': ['车辆维保', '车辆保养']},
        'vehicle_fee': {'label': '车辆费用', 'module': '办公管理', 'aliases': ['车辆费用']},
        'vehicle_oil': {'label': '车辆加油', 'module': '办公管理', 'aliases': ['车辆加油']},
        'seal': {'label': '印章', 'module': '办公管理', 'aliases': ['印章']},
        'seal_application': {'label': '用印申请', 'module': '办公管理', 'aliases': ['用印申请']},
        'meeting_room': {'label': '会议室', 'module': '办公管理', 'aliases': ['会议室']},
        'meeting_reservation': {'label': '会议预约', 'module': '办公管理', 'aliases': ['会议预约']},
    }
    QUERY_SUMMARY_RESOURCES = {'order', 'contract'}

    def get_capability_catalog(self) -> list[dict[str, Any]]:
        capabilities = []
        capabilities.extend(self._build_query_capabilities())
        capabilities.extend(self._build_write_capabilities())
        return capabilities

    def build_prompt_context(self, max_items: int = 24) -> str:
        lines = ['项目MCP能力目录（用于意图识别与执行规划）：']
        for capability in self.get_capability_catalog()[:max_items]:
            operations = ', '.join(capability.get('operations') or [])
            skills = ', '.join(capability.get('skill_tags') or [])
            lines.append(
                f"- {capability['resource']} | {capability['module']} | {capability['intent_mode']} | "
                f"ops={operations} | permission={capability.get('permission_code') or '按模块控制'} | skills={skills}"
            )
        return '\n'.join(lines)

    def build_runtime_context(self, query: str, intent_result: dict[str, Any] | None = None) -> dict[str, Any]:
        intent_result = intent_result or {}
        matched_capabilities = self.match_capabilities(query, intent_result)
        query_plan = self.build_query_plan(query, intent_result)
        skill_hints = []
        for capability in matched_capabilities:
            for tag in capability.get('skill_tags') or []:
                if tag not in skill_hints:
                    skill_hints.append(tag)

        return {
            'enabled': True,
            'protocol': 'project-mcp',
            'matched_capabilities': matched_capabilities,
            'skill_hints': skill_hints,
            'query_plan': query_plan,
        }

    def build_query_plan(
            self,
            query: str,
            intent_result: dict[str, Any] | None = None) -> dict[str, Any]:
        intent_result = intent_result or {}
        query_lower = str(query or '').lower()
        action = intent_result.get('action') or self._infer_operation_from_query(query_lower) or 'list'
        resources = self._collect_candidate_resources(query_lower, intent_result)
        resources = self._normalize_composite_resources(query_lower, resources)
        resources = [
            resource for resource in resources
            if resource in self.RESOURCE_METADATA
        ]
        resource_actions = self._infer_resource_actions(query_lower, resources, action)

        if (
                intent_result.get('intent') not in {None, 'DATA_QUERY'} or
                action not in {'list', 'detail', 'count', 'summary', 'query'} or
                len(resources) < 2):
            return {
                'type': 'single',
                'mode': 'single',
                'resources': resources[:1],
                'root_resource': resources[0] if resources else None,
                'action': action,
            }

        related_root = None
        for candidate_root, related_resources in self.RELATED_QUERY_RESOURCES.items():
            if candidate_root in resources and any(
                    resource in related_resources for resource in resources):
                related_root = candidate_root
                break

        root_aliases = []
        if related_root:
            metadata = self.RESOURCE_METADATA.get(related_root) or {}
            root_aliases = [metadata.get('label'), *(metadata.get('aliases') or [])]
        root_scoped = any(
            f'{prefix}{alias}'.lower() in query_lower
            for prefix in ('每个', '每一', '各个', '各', '逐个')
            for alias in root_aliases
            if alias
        )
        root_scoped = root_scoped or self._has_named_root_scope(
            query_lower,
            related_root,
            intent_result,
        )
        mixed_actions = len(set(resource_actions.values())) > 1
        separate_sections = (
            any(marker in query_lower for marker in ('分别', '各有', '各自', '单独', '分开'))
            and not root_scoped
        )
        if mixed_actions and not root_scoped:
            separate_sections = True
        root_resource = None if separate_sections else related_root

        if root_resource:
            ordered_resources = [root_resource] + [
                resource for resource in resources if resource != root_resource
            ]
            mode = 'related'
        else:
            ordered_resources = resources
            mode = 'parallel'

        relation_limits = self._infer_relation_limits(
            query_lower, root_resource, ordered_resources
        )
        relation_item_filters = self._infer_relation_item_filters(
            query_lower, root_resource, ordered_resources, intent_result
        )
        relation_filters = self._infer_relation_filters(
            query_lower, root_resource, ordered_resources
        )
        for resource in relation_item_filters:
            relation_filters.setdefault(resource, 'exists')

        return {
            'type': 'composite',
            'mode': mode,
            'resources': ordered_resources[:6],
            'root_resource': root_resource,
            'action': 'list' if action in {'query', 'detail'} else action,
            'resource_actions': resource_actions,
            'relation_filters': relation_filters,
            'relation_sort': self._infer_relation_sort(
                query_lower, root_resource, ordered_resources
            ),
            'relation_aggregates': self._infer_relation_aggregates(
                query_lower,
                root_resource,
                ordered_resources,
                resource_actions,
                relation_limits,
            ),
            'relation_limits': relation_limits,
            'relation_orders': self._infer_relation_orders(relation_limits),
            'relation_item_filters': relation_item_filters,
            'relation_item_join': self._infer_relation_item_join(
                query_lower, relation_item_filters
            ),
            'limit': self._infer_query_limit(query_lower),
        }

    @staticmethod
    def _normalize_composite_resources(query_lower: str, resources: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(resources))
        if (
                '报销' in query_lower and
                any(resource in normalized for resource in ('expense', 'finance')) and
                'finance_expense' not in normalized):
            normalized.append('finance_expense')
        department_context = (
            'employee' in normalized and
            'finance_expense' in normalized and
            ('部门' in query_lower or re.search(r'[\u4e00-\u9fa5a-z0-9]{1,12}部', query_lower))
        )
        if department_context and 'department' not in normalized:
            normalized.insert(0, 'department')

        if (
                'project' in normalized and
                'finance_budget' in normalized and
                '预算' in query_lower and
                any(marker in query_lower for marker in ('每个项目', '各项目', '项目的预算'))):
            normalized = [resource for resource in normalized if resource != 'finance_budget']
        return normalized

    @staticmethod
    def _has_named_root_scope(
            query_lower: str,
            root_resource: str | None,
            intent_result: dict[str, Any]) -> bool:
        if not root_resource:
            return False
        entities = intent_result.get('entities') or {}
        if root_resource == 'customer':
            customer_name = str(
                intent_result.get('customer_name') or entities.get('customer_name') or ''
            )
            if customer_name and re.search(r'[,，、]|\s和\s?|以及|及', customer_name):
                return True
            named_scope = re.search(
                r'^(.{2,}?)(?:和|与|及|、)(.{2,}?)(?:各有|各自|分别)',
                query_lower,
            )
            if not named_scope:
                return False
            generic_names = {
                str(alias).lower()
                for metadata in ProjectMCPService.RESOURCE_METADATA.values()
                for alias in [metadata.get('label'), *(metadata.get('aliases') or [])]
                if alias
            }
            names = [name.strip(' ，,的') for name in named_scope.groups()]
            return all(name and name not in generic_names for name in names)
        if root_resource == 'department':
            first_name = re.search(r'^([^\s和、,，及与]{1,12}部)', query_lower)
            more_names = re.findall(r'[和、,，及与]([^\s和、,，及与]{1,12}部)', query_lower)
            return bool(first_name and more_names)
        return False

    def _infer_resource_actions(
            self, query_lower: str, resources: list[str], default_action: str) -> dict[str, str]:
        normalized_default = 'list' if default_action in {'query', 'detail'} else default_action
        actions = {}
        summary_markers = (
            '总金额', '金额合计', '总额', '金额', '预算合计', '总预算',
            '累计工时', '工时合计', '总工时',
        )
        count_markers = ('有多少', '多少', '数量', '人数', '几个', '总数')
        boundaries = '，,。；;'
        for resource in resources:
            metadata = self.RESOURCE_METADATA.get(resource) or {}
            aliases = [metadata.get('label'), *(metadata.get('aliases') or [])]
            positions = [
                (query_lower.find(str(alias).lower()), str(alias).lower())
                for alias in aliases if alias and str(alias).lower() in query_lower
            ]
            action = normalized_default
            if positions:
                position, alias = min(positions, key=lambda item: item[0])
                left = max([query_lower.rfind(mark, 0, position) for mark in boundaries] + [-1]) + 1
                right_candidates = [
                    query_lower.find(mark, position + len(alias))
                    for mark in boundaries
                ]
                right_candidates = [item for item in right_candidates if item >= 0]
                right = min(right_candidates) if right_candidates else len(query_lower)
                segment = query_lower[left:right]
                metric_candidates = []
                for metric_action, markers in (
                        ('summary', summary_markers), ('count', count_markers)):
                    for marker in markers:
                        marker_position = segment.find(marker)
                        if marker_position >= 0:
                            absolute_position = left + marker_position
                            metric_candidates.append((
                                abs(absolute_position - (position + len(alias))),
                                metric_action,
                            ))
                if metric_candidates:
                    action = min(metric_candidates, key=lambda item: item[0])[1]
                elif len([item for item in resources if any(
                        alias_text and str(alias_text).lower() in segment
                        for alias_text in [
                            (self.RESOURCE_METADATA.get(item) or {}).get('label'),
                            *((self.RESOURCE_METADATA.get(item) or {}).get('aliases') or []),
                        ])]) == 1:
                    if any(marker in segment for marker in summary_markers):
                        action = 'summary'
                    elif any(marker in segment for marker in count_markers):
                        action = 'count'
            actions[resource] = action
        return actions

    def _infer_relation_filters(
            self, query_lower: str, root_resource: str | None, resources: list[str]) -> dict[str, str]:
        if not root_resource:
            return {}
        filters = {}
        for resource in resources:
            if resource == root_resource:
                continue
            aliases = self._resource_aliases(resource)
            if any(
                    phrase in query_lower
                    for alias in aliases
                    for phrase in (f'没有{alias}', f'没{alias}', f'无{alias}', f'还没{alias}', f'未{alias}')):
                filters[resource] = 'missing'
            elif resource == 'invoice' and any(
                    phrase in query_lower for phrase in ('没开票', '还没开票', '未开票')):
                filters[resource] = 'missing'
            elif '但' in query_lower and any(
                    phrase in query_lower
                    for alias in aliases
                    for phrase in (f'有{alias}', f'存在{alias}')):
                filters[resource] = 'exists'
        return filters

    def _infer_relation_sort(
            self, query_lower: str, root_resource: str | None, resources: list[str]) -> dict[str, str]:
        if not root_resource:
            return {}
        for resource in resources:
            if resource == root_resource:
                continue
            if (
                    resource == 'order' and
                    any(marker in query_lower for marker in ('成交金额', '销售金额', '销售额')) and
                    any(marker in query_lower for marker in ('前', '排行', '排名', '最高', '从高到低'))):
                return {'resource': resource, 'metric': 'amount', 'direction': 'desc'}
            for alias in self._resource_aliases(resource):
                if f'{alias}最多' in query_lower:
                    return {'resource': resource, 'metric': 'count', 'direction': 'desc'}
                if f'{alias}最少' in query_lower:
                    return {'resource': resource, 'metric': 'count', 'direction': 'asc'}
                if (
                        alias in query_lower and
                        '金额' in query_lower and
                        any(marker in query_lower for marker in ('前', '排行', '排名', '最高', '从高到低'))):
                    return {'resource': resource, 'metric': 'amount', 'direction': 'desc'}
        return {}

    def _infer_relation_aggregates(
            self,
            query_lower: str,
            root_resource: str | None,
            resources: list[str],
            resource_actions: dict[str, str],
            relation_limits: dict[str, int] | None = None) -> dict[str, list[str]]:
        if not root_resource:
            return {}
        field_mapping = {
            'order': 'amount',
            'contract': 'amount',
            'invoice': 'amount',
            'workhour': 'hours',
            'finance_expense': 'cost',
            'inventory': 'quantity',
        }
        aggregates = {}
        for resource in resources:
            field = field_mapping.get(resource)
            if (
                    resource != root_resource and
                    field and
                    resource_actions.get(resource) == 'summary' and
                    resource not in (relation_limits or {})):
                aggregates[resource] = [field]
        return aggregates

    def _infer_relation_limits(
            self, query_lower: str, root_resource: str | None, resources: list[str]) -> dict[str, int]:
        if not root_resource:
            return {}
        limits = {}
        for resource in resources:
            if resource == root_resource:
                continue
            for alias in self._resource_aliases(resource):
                escaped_alias = re.escape(alias)
                if re.search(
                        rf'(?:最近|最新|最后)(?:的)?\s*(?:一|1)?\s*(?:笔|条|个|份)?\s*{escaped_alias}',
                        query_lower):
                    limits[resource] = 1
                    break
        return limits

    @staticmethod
    def _infer_relation_orders(relation_limits: dict[str, int]) -> dict[str, dict[str, str]]:
        date_fields = {
            'order': 'order_date',
            'contract': 'sign_date',
            'project_document': 'create_time',
            'workhour': 'work_date',
            'followup': 'follow_time',
            'approval_record': 'create_time',
            'approval_task': 'created_at',
            'inventory': 'create_time',
            'alert': 'create_time',
        }
        return {
            resource: {'field': date_fields[resource], 'direction': 'desc'}
            for resource in relation_limits
            if resource in date_fields
        }

    def _infer_relation_item_filters(
            self,
            query_lower: str,
            root_resource: str | None,
            resources: list[str],
            intent_result: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
        if not root_resource:
            return {}
        filters = {}
        intent_result = intent_result or {}
        entities = intent_result.get('entities') or {}
        if 'order' in resources:
            order_filters = {}
            status = intent_result.get('status') or entities.get('status')
            status_aliases = {
                '已完成': 'completed', '完成': 'completed', 'completed': 'completed',
                '已取消': 'cancelled', '取消': 'cancelled', 'cancelled': 'cancelled',
                '处理中': 'processing', 'processing': 'processing',
                '已确认': 'confirmed', 'confirmed': 'confirmed',
            }
            normalized_status = status_aliases.get(str(status or '').strip().lower())
            if normalized_status:
                order_filters['status'] = normalized_status
            elif any(marker in query_lower for marker in ('已完成订单', '完成订单', '成交订单', '成交金额')):
                order_filters['status'] = 'completed'
            elif any(marker in query_lower for marker in ('已取消订单', '取消订单')):
                order_filters['status'] = 'cancelled'

            time_range = intent_result.get('time_range') or entities.get('time_range')
            if not time_range:
                for marker, value in (
                        ('上个月', 'last_month'), ('上月', 'last_month'),
                        ('本个月', 'this_month'), ('本月', 'this_month'),
                        ('昨天', 'yesterday'), ('今天', 'today'),
                        ('上周', 'last_week'), ('本周', 'this_week')):
                    if marker in query_lower:
                        time_range = value
                        break
            if time_range:
                order_filters['time_range'] = time_range
            if order_filters:
                filters['order'] = order_filters
        if (
                'inventory' in resources and
                '可用库存' in query_lower and
                re.search(r'可用库存\s*(?:为|是|等于|=|≤|小于等于)?\s*(?:0|零)', query_lower)):
            filters['inventory'] = {'available_quantity__lte': 0}
        if 'alert' in resources and any(
                marker in query_lower for marker in ('未处理预警', '待处理预警', '未处理的预警')):
            filters['alert'] = {'status': 'pending'}
        return filters

    @staticmethod
    def _infer_relation_item_join(
            query_lower: str, relation_item_filters: dict[str, dict[str, Any]]) -> dict[str, Any]:
        if (
                '物料' in query_lower and
                {'inventory', 'alert'}.issubset(relation_item_filters)):
            return {
                'resources': ['inventory', 'alert'],
                'field': 'item_code',
            }
        return {}

    def _resource_aliases(self, resource: str) -> list[str]:
        metadata = self.RESOURCE_METADATA.get(resource) or {}
        aliases = [metadata.get('label'), *(metadata.get('aliases') or [])]
        return [str(alias).lower() for alias in aliases if alias]

    @staticmethod
    def _infer_query_limit(query_lower: str) -> int | None:
        match = re.search(r'前\s*(\d{1,3})\s*(?:个|条)?', query_lower)
        if not match:
            return None
        return min(max(int(match.group(1)), 1), 50)

    def match_capabilities(self, query: str, intent_result: dict[str, Any] | None = None, limit: int = 5) -> list[dict[str, Any]]:
        intent_result = intent_result or {}
        query_lower = str(query or '').lower()
        catalog = self.get_capability_catalog()
        resources = self._collect_candidate_resources(query_lower, intent_result)
        desired_operations = self._resolve_desired_operations(intent_result, query_lower)

        matched = []
        if resources:
            for resource in resources:
                for capability in catalog:
                    if capability['resource'] != resource:
                        continue
                    operations = capability.get('operations') or []
                    if desired_operations and not any(operation in operations for operation in desired_operations):
                        continue
                    matched.append(self._public_capability(capability))
        else:
            for capability in catalog:
                operations = capability.get('operations') or []
                if desired_operations and not any(operation in operations for operation in desired_operations):
                    continue
                matched.append(self._public_capability(capability))

        if matched:
            return matched[:limit]

        for capability in catalog:
            if self._matches_alias(query_lower, capability['resource']):
                matched.append(self._public_capability(capability))
        return matched[:limit]

    def _build_query_capabilities(self) -> list[dict[str, Any]]:
        capabilities = []
        permission_mapping = self._get_query_permission_mapping()
        for resource, metadata in self.RESOURCE_METADATA.items():
            permission_code = permission_mapping.get(resource)
            if permission_code is None:
                continue
            base_capability = {
                'resource': resource,
                'module': metadata['module'],
                'label': metadata['label'],
                'intent_mode': 'query',
                'execution_mode': 'query_service',
                'permission_code': permission_code,
                'skill_tags': self._skill_tags_for_query(resource),
                'aliases': metadata['aliases'],
            }
            capabilities.append({
                **base_capability,
                'id': f'query.{resource}.list',
                'operations': ['list', 'detail'],
            })
            capabilities.append({
                **base_capability,
                'id': f'query.{resource}.count',
                'operations': ['count'],
            })
            if resource in self.QUERY_SUMMARY_RESOURCES:
                capabilities.append({
                    **base_capability,
                    'id': f'query.{resource}.summary',
                    'operations': ['summary'],
                })
        return capabilities

    def _build_write_capabilities(self) -> list[dict[str, Any]]:
        capabilities = []
        for resource, config in self._get_business_handoff_config().items():
            module = config.get('module') or self.RESOURCE_METADATA.get(resource, {}).get('module') or '业务模块'
            label = config.get('name') or self.RESOURCE_METADATA.get(resource, {}).get('label') or resource
            aliases = self.RESOURCE_METADATA.get(resource, {}).get('aliases') or [label]
            permission_base = config.get('permission_base')
            action_urls = config.get('action_urls') or {}
            create_target = config.get('create_url') or config.get('create_url_template')
            if create_target and self._write_operation_enabled(config, 'create'):
                capabilities.append({
                    'id': f'write.{resource}.create',
                    'resource': resource,
                    'module': module,
                    'label': label,
                    'intent_mode': 'write',
                    'execution_mode': 'business_handoff',
                    'operations': ['create'],
                    'permission_code': self._resolve_write_permission_code(config, 'create', permission_base),
                    'target_url': create_target,
                    'skill_tags': self._skill_tags_for_write(resource, 'create'),
                    'aliases': aliases,
                    'input_schema': self._build_write_input_schema(resource, 'create'),
                })
            edit_target = config.get('edit_url_template') or config.get('list_url')
            if edit_target:
                if self._write_operation_enabled(config, 'update'):
                    capabilities.append({
                        'id': f'write.{resource}.update',
                        'resource': resource,
                        'module': module,
                        'label': label,
                        'intent_mode': 'write',
                        'execution_mode': 'business_handoff',
                        'operations': ['update'],
                        'permission_code': self._resolve_write_permission_code(config, 'update', permission_base),
                        'target_url': edit_target,
                        'skill_tags': self._skill_tags_for_write(resource, 'update'),
                        'aliases': aliases,
                        'input_schema': self._build_write_input_schema(resource, 'update'),
                    })
                if self._write_operation_enabled(config, 'delete'):
                    capabilities.append({
                        'id': f'write.{resource}.delete',
                        'resource': resource,
                        'module': module,
                        'label': label,
                        'intent_mode': 'write',
                        'execution_mode': 'business_handoff',
                        'operations': ['delete'],
                        'permission_code': self._resolve_write_permission_code(config, 'delete', permission_base),
                        'target_url': edit_target,
                        'skill_tags': self._skill_tags_for_write(resource, 'delete'),
                        'aliases': aliases,
                        'input_schema': self._build_write_input_schema(resource, 'delete'),
                    })
            for operation, target_url in action_urls.items():
                if not self._write_operation_enabled(config, operation):
                    continue
                capabilities.append({
                    'id': f'write.{resource}.{operation}',
                    'resource': resource,
                    'module': module,
                    'label': label,
                    'intent_mode': 'write',
                    'execution_mode': 'business_handoff',
                    'operations': [operation],
                    'permission_code': self._resolve_write_permission_code(config, operation, permission_base),
                    'target_url': target_url,
                    'skill_tags': self._skill_tags_for_write(resource, operation),
                    'aliases': aliases,
                    'input_schema': self._build_write_input_schema(resource, operation),
                })
        return capabilities

    def _write_operation_enabled(self, config: dict[str, Any], operation: str) -> bool:
        write_operations = config.get('write_operations')
        if write_operations is not None:
            return operation in write_operations
        permission_config = config.get('permission')
        if isinstance(permission_config, dict):
            return operation in permission_config
        return True

    def _collect_candidate_resources(self, query_lower: str, intent_result: dict[str, Any]) -> list[str]:
        resources = []
        primary = intent_result.get('data_type')
        if primary:
            resources.append(primary)
        explicit_candidates = (intent_result.get('entities') or {}).get('candidate_data_types') or []
        for candidate in explicit_candidates:
            if candidate not in resources:
                resources.append(candidate)
        if primary and not explicit_candidates:
            return resources
        if len(resources) > 1:
            return resources
        matched = []
        for resource, metadata in self.RESOURCE_METADATA.items():
            aliases = [metadata.get('label'), *(metadata.get('aliases') or [])]
            for alias in aliases:
                alias_lower = str(alias or '').lower()
                if not alias_lower or not self._matches_resource_alias(query_lower, alias_lower):
                    continue
                start = query_lower.find(alias_lower)
                if start >= 0:
                    matched.append((resource, start, start + len(alias_lower), len(alias_lower)))
                break

        # Prefer a specific phrase over a shorter alias contained in it. This
        # keeps "审批类型" scoped to approval_type instead of also querying
        # the broader approval resource, while still allowing explicit
        # separate phrases such as "审批单和审批类型" to match both.
        contained_resources = {
            resource for resource, start, end, length in matched
            if any(
                other_resource != resource and other_start <= start and end <= other_end
                and other_length > length
                for other_resource, other_start, other_end, other_length in matched
            )
        }
        for resource, _start, _end, _length in matched:
            if resource not in contained_resources and resource not in resources:
                resources.append(resource)
        return resources

    @staticmethod
    def _matches_resource_alias(query_lower: str, alias: str) -> bool:
        alias = str(alias or '').lower()
        if not alias or alias not in query_lower:
            return False
        # “本月报销” contains “月报”, but it names reimbursement rather than
        # a monthly report. Keep the short alias usable in “查询月报”.
        if alias == '月报' and re.search(r'(?:本|上|下)月报销', query_lower):
            return False
        return True

    def _resolve_desired_operations(
            self,
            intent_result: dict[str, Any],
            query_lower: str = '') -> list[str]:
        action = intent_result.get('action')
        if action in {'create', 'update', 'delete', 'approve', 'reject', 'submit', 'publish', 'withdraw', 'stock', 'list', 'detail', 'count', 'summary'}:
            return [action]
        if intent_result.get('intent') == 'DATA_QUERY':
            return ['list', 'count', 'summary']
        if intent_result.get('intent') == 'DATA_CREATE':
            return ['create']
        if intent_result.get('intent') == 'DATA_UPDATE':
            return ['update', 'approve', 'reject', 'submit', 'publish', 'withdraw', 'stock']
        if intent_result.get('intent') == 'DATA_DELETE':
            return ['delete']
        inferred = self._infer_operation_from_query(query_lower)
        if inferred:
            return [inferred]
        return []

    @staticmethod
    def _infer_operation_from_query(query_lower: str) -> str | None:
        # Write and workflow verbs must win over generic read words in compound
        # requests such as "查询后修改客户"; otherwise a mutating request can
        # be silently downgraded to a read-only plan.
        operation_markers = (
            ('withdraw', ('撤回审批', '撤回流程', '撤回申请', '撤回')),
            ('reject', ('驳回审批', '拒绝审批', '退回审批', '驳回')),
            ('approve', ('审批通过', '审核通过', '批准通过', '处理预警')),
            ('publish', ('发布公告', '发布公文', '下发公文', '发布')),
            ('stock', ('入库确认', '出库确认', '执行入库', '执行出库')),
            ('delete', ('删除', '移除', '删掉', '清除')),
            ('update', ('修改', '更新', '更改', '调整', '编辑', '改成', '改为', '变更为')),
            ('create', ('添加', '新增', '创建', '增加', '新建', '录入', '登记')),
            ('submit', ('提交审批', '提交任务', '提交汇报', '提交', '送审', '提审')),
        )
        for operation, markers in operation_markers:
            if operation == 'approve' and re.search(r'(?:未|待)处理预警', query_lower):
                continue
            if any(marker in query_lower for marker in markers):
                return operation
        if any(marker in query_lower for marker in ('多少', '几个', '数量', '总数', '统计', '合计')):
            return 'count'
        if any(marker in query_lower for marker in ('详情', '明细')):
            return 'detail'
        if any(marker in query_lower for marker in (
                '查询', '查看', '查一下', '查下', '看一下', '看下', '看看',
                '有哪些', '列出', '显示', '展示', '列表', '记录', '待审批', '待办', '我发起的', '我提交的',
                '已提交', '已审批', '已发布')):
            return 'list'

        return None

    def _public_capability(self, capability: dict[str, Any]) -> dict[str, Any]:
        public = {
            'id': capability['id'],
            'resource': capability['resource'],
            'label': capability['label'],
            'module': capability['module'],
            'intent_mode': capability['intent_mode'],
            'execution_mode': capability['execution_mode'],
            'operations': list(capability.get('operations') or []),
            'permission_code': capability.get('permission_code'),
            'target_url': capability.get('target_url'),
            'skill_tags': list(capability.get('skill_tags') or []),
        }
        if capability.get('input_schema'):
            public['input_schema'] = capability['input_schema']
        return public

    @lru_cache(maxsize=512)
    def _build_write_input_schema(self, resource: str, operation: str) -> dict[str, Any]:
        if operation == 'delete':
            return {
                'type': 'object',
                'properties': {'object_ids': {'type': 'array', 'items': {'type': 'integer'}}},
                'required': ['object_ids'],
                'additionalProperties': False,
            }

        try:
            from apps.ai.services.action_gateway import AIActionGateway

            adapter = AIActionGateway().get_adapter(resource)
        except (ImportError, KeyError):
            return {'type': 'object', 'properties': {}, 'required': []}

        allowed = self._adapter_field_set(adapter, resource)
        required = set(getattr(adapter, 'required_create_fields', None) or set()) if operation == 'create' else set()
        properties = {field: self._field_schema(adapter, field) for field in sorted(allowed)}
        if operation != 'create':
            properties['object_ids'] = {
                'type': 'array',
                'items': {'type': 'integer'},
                'minItems': 1,
            }
            required.add('object_ids')
        return {
            'type': 'object',
            'properties': properties,
            'required': sorted(field for field in required if field in properties),
            'additionalProperties': False,
        }

    def _adapter_field_set(self, adapter, resource: str) -> set[str]:
        fields: set[str] = set()
        adapter_resource = getattr(adapter, 'resource', resource)
        for attribute in ('allowed_create_fields', 'allowed_fields', 'allowed_update_fields'):
            configured = getattr(adapter, attribute, None)
            if isinstance(configured, dict):
                configured = configured.get(resource) or configured.get(adapter_resource)
            if configured:
                fields.update(configured)
        config = getattr(adapter, 'CONFIG', None)
        if isinstance(config, dict):
            selected = config.get(resource) or config.get(adapter_resource) or {}
            fields.update(selected.get('allowed_fields') or selected.get('allowed') or set())
            fields.difference_update(selected.get('system_fields') or set())
        return fields

    def _field_schema(self, adapter, field_name: str) -> dict[str, Any]:
        get_model = getattr(adapter, '_get_model', None)
        if not callable(get_model):
            return {}
        try:
            model = get_model()
            field = model._meta.get_field(field_name)
        except Exception:
            try:
                model = get_model()
                field = model._meta.get_field(field_name[:-3] if field_name.endswith('_id') else field_name)
            except Exception:
                return {}

        internal_type = field.get_internal_type()
        if internal_type in {'AutoField', 'BigAutoField', 'IntegerField', 'BigIntegerField', 'PositiveIntegerField', 'PositiveSmallIntegerField', 'SmallIntegerField', 'ForeignKey', 'OneToOneField'}:
            schema_type = 'integer'
        elif internal_type in {'DecimalField', 'FloatField'}:
            schema_type = 'number'
        elif internal_type in {'BooleanField', 'NullBooleanField'}:
            schema_type = 'boolean'
        elif internal_type == 'JSONField':
            schema_type = ['object', 'array']
        else:
            schema_type = 'string'
        result = {'type': schema_type, 'description': str(getattr(field, 'verbose_name', field_name))}
        if field.max_length and schema_type == 'string':
            result['maxLength'] = field.max_length
        if internal_type == 'UUIDField':
            result['format'] = 'uuid'
        if internal_type in {'DateField', 'DateTimeField', 'TimeField'}:
            result['format'] = {'DateField': 'date', 'DateTimeField': 'date-time', 'TimeField': 'time'}[internal_type]
        if field.is_relation and field.target_field.get_internal_type() == 'UUIDField':
            result.update({'type': 'string', 'format': 'uuid'})
            schema_type = 'string'
        if field.null:
            result['type'] = (schema_type if isinstance(schema_type, list) else [schema_type]) + ['null']
        if field.choices:
            result['enum'] = [value for value, _label in field.flatchoices] + ([None] if field.null else [])
            result['enumNames'] = [str(label) for _value, label in field.flatchoices] + (['未设置'] if field.null else [])
        return result

    def _skill_tags_for_query(self, resource: str) -> list[str]:
        tags = ['query_execute', 'permission_guard']
        if resource in {'order', 'customer', 'contract', 'followup', 'contact'}:
            tags.append('crm_query')
        if resource in {'approval', 'approval_type', 'approval_step', 'approval_record', 'approval_flow_edge', 'approval_flow', 'approval_task'}:
            tags.append('approval_query')
        if resource.startswith('disk'):
            tags.append('file_query')
        if resource.startswith('production') or resource in {'procedureset', 'bom', 'process', 'quality_check', 'datacollection'}:
            tags.append('production_query')
        return tags

    def _skill_tags_for_write(self, resource: str, operation: str) -> list[str]:
        tags = ['record_write', 'permission_guard', 'confirm_before_write']
        if operation in {'update', 'delete'}:
            tags.append('rollback_supported')
        if operation in {'approve', 'reject', 'submit', 'publish', 'withdraw', 'stock'}:
            tags.extend(['workflow_action', 'rollback_supported'])
        if resource in {'approval', 'approval_type', 'approval_step', 'approval_flow_edge', 'approval_flow', 'approval_task'}:
            tags.append('approval_flow_control')
        if resource.startswith('disk'):
            tags.append('file_write')
        return tags

    def _build_write_permission_code(self, permission_base: str | None, action_prefix: str) -> str | None:
        if not permission_base:
            return None
        return f'user.{action_prefix}_{permission_base}'

    def _resolve_write_permission_code(self, config: dict[str, Any], action: str, permission_base: str | None) -> str | None:
        permission_config = config.get('permission')
        if isinstance(permission_config, dict):
            selected = permission_config.get(action) or permission_config.get('query')
            if isinstance(selected, dict):
                return selected.get('full_code') or selected.get('codename')
            if isinstance(selected, str):
                return selected
        action_prefix_map = {'create': 'add', 'update': 'change', 'delete': 'delete'}
        return self._build_write_permission_code(permission_base, action_prefix_map.get(action, action))

    def _get_query_permission_mapping(self) -> dict[str, str]:
        from apps.ai.services.query_service import QueryService

        return dict(QueryService().permission_mapping)

    def _get_business_handoff_config(self) -> dict[str, dict[str, Any]]:
        from apps.ai.services.enhanced_intent_service import EnhancedIntentService

        return dict(EnhancedIntentService.BUSINESS_HANDOFF_CONFIG)

    def _matches_alias(self, query_lower: str, resource: str) -> bool:
        metadata = self.RESOURCE_METADATA.get(resource) or {}
        aliases = metadata.get('aliases') or []
        return any(alias.lower() in query_lower for alias in aliases)


project_mcp_service = ProjectMCPService()
