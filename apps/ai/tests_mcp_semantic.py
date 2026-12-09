from unittest.mock import patch

from django.test import SimpleTestCase

from apps.ai.services.project_mcp_service import project_mcp_service


class ProjectMCPSemanticCoverageTests(SimpleTestCase):
    def test_every_declared_resource_label_is_discoverable(self):
        """每个业务资源都必须能由用户可见名称命中能力目录。"""
        for resource, metadata in project_mcp_service.RESOURCE_METADATA.items():
            with self.subTest(resource=resource):
                verb = '请查询' if resource in project_mcp_service._get_query_permission_mapping() else '请新增'
                matches = project_mcp_service.match_capabilities(verb + metadata['label'])
                self.assertIn(resource, {item['resource'] for item in matches})

    def test_common_aliases_are_discoverable_for_every_resource(self):
        for resource, metadata in project_mcp_service.RESOURCE_METADATA.items():
            for alias in metadata.get('aliases') or []:
                with self.subTest(resource=resource, alias=alias):
                    verb = '查看' if resource in project_mcp_service._get_query_permission_mapping() else '新增'
                    matches = project_mcp_service.match_capabilities(verb + alias)
                    self.assertIn(resource, {item['resource'] for item in matches})

    def test_mutating_verbs_win_over_generic_query_words(self):
        cases = {
            '查询后修改客户名称': 'update',
            '查询并删除这条订单': 'delete',
            '查看后新增一条跟进记录': 'create',
            '查询待审批并审批通过': 'approve',
            '查看库存后执行入库': 'stock',
            '查询并提交审批': 'submit',
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(project_mcp_service._infer_operation_from_query(query), expected)

    def test_read_verbs_keep_count_detail_and_list_semantics(self):
        cases = {
            '客户总数是多少': 'count',
            '查看客户详情': 'detail',
            '列出最近的客户': 'list',
            '查询未处理预警': 'list',
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(project_mcp_service._infer_operation_from_query(query), expected)

    def test_compound_alias_does_not_turn_reimbursement_into_monthly_report(self):
        self.assertEqual(
            project_mcp_service._collect_candidate_resources('查询本月报销', {}),
            ['finance_expense'],
        )

    def test_compound_query_requires_every_explicit_read_resource(self):
        from apps.ai.services.mcp_assistant import MCPAssistant

        tools = [{'name': 'business_query', 'inputSchema': {
            'properties': {'resource': {'enum': ['inventory', 'alert']}}
        }}]
        self.assertEqual(
            MCPAssistant._required_query_resources('查询库存并列出未处理预警', tools),
            {'inventory', 'alert'},
        )

    def test_alert_schema_exposes_normalized_status_values(self):
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime

        schema = ProjectMCPRuntime.query_schema('alert')
        self.assertEqual(
            schema['filters']['properties']['status']['enum'],
            ['pending', 'processed', 'ignored'],
        )

    def test_catalogue_schemas_reject_unknown_write_fields(self):
        from apps.ai.services.mcp_runtime import validate_input

        for capability in project_mcp_service.get_capability_catalog():
            if capability['intent_mode'] != 'write' or not capability.get('input_schema'):
                continue
            schema = capability['input_schema']
            with self.subTest(capability=capability['id']):
                value = {'unknown_field': 'must be rejected'}
                if 'object_ids' in schema.get('required', []):
                    value['object_ids'] = [1]
                with self.assertRaises(ValueError):
                    validate_input(value, schema)

    def test_runtime_tools_expose_separate_query_write_and_native_contracts(self):
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime

        user = type('User', (), {
            'is_authenticated': True, 'is_active': True, 'status': 1,
            'is_superuser': True,
        })()
        with patch.object(ProjectMCPRuntime, 'capabilities', return_value=[
            {'resource': 'customer', 'intent_mode': 'query'},
            {'resource': 'personal_note', 'intent_mode': 'write'},
            {'resource': 'native:inventory.warehouse.list', 'intent_mode': 'query'},
        ]):
            tools = ProjectMCPRuntime().list_tools(user)

        by_name = {tool['name']: tool for tool in tools}
        self.assertEqual(by_name['business_query']['inputSchema']['properties']['resource']['enum'], ['customer'])
        self.assertEqual(by_name['business_prepare']['inputSchema']['properties']['resource']['enum'], ['personal_note'])
        self.assertEqual(
            by_name['native_operation_schema']['inputSchema']['properties']['operation_name']['enum'],
            ['inventory.warehouse.list'],
        )
        for tool in tools:
            self.assertFalse(tool['inputSchema']['additionalProperties'])

    def test_specific_aliases_do_not_pull_in_broader_resources(self):
        cases = {
            '查询审批类型': {'approval_type'},
            '查看项目文档': {'project_document'},
            '列出个人任务': {'personal_task'},
            '查询会议纪要': {'meeting_minutes'},
            '查看网盘文件夹': {'disk_folder'},
            '查询车辆维保': {'vehicle_maintenance'},
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(
                    set(project_mcp_service._collect_candidate_resources(query.lower(), {})),
                    expected,
                )

    def test_explicit_separate_phrases_still_support_composite_queries(self):
        resources = project_mcp_service._collect_candidate_resources('查询审批单和审批类型', {})
        self.assertEqual(set(resources), {'approval', 'approval_type'})

    def test_workflow_and_inventory_verbs_are_classified_without_read_downgrade(self):
        cases = {
            '审批通过待办审批': 'approve',
            '驳回这条审批申请': 'reject',
            '提交这条审批申请': 'submit',
            '发布这条公告': 'publish',
            '撤回这条审批申请': 'withdraw',
            '把订单收款状态改为已收款': 'update',
            '执行入库': 'stock',
            '查询未处理预警': 'list',
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(project_mcp_service._infer_operation_from_query(query), expected)

    def test_semantic_matrix_covers_every_declared_resource_and_enabled_write(self):
        catalog = project_mcp_service.get_capability_catalog()
        for resource, metadata in project_mcp_service.RESOURCE_METADATA.items():
            label = metadata['label']
            query_capabilities = [item for item in catalog
                                  if item['resource'] == resource and item['intent_mode'] == 'query']
            if query_capabilities:
                with self.subTest(resource=resource, action='list'):
                    matches = project_mcp_service.match_capabilities('查询' + label, limit=100)
                    self.assertTrue(any(item['resource'] == resource and 'list' in item['operations']
                                        for item in matches))
                with self.subTest(resource=resource, action='count'):
                    matches = project_mcp_service.match_capabilities('统计' + label, limit=100)
                    self.assertTrue(any(item['resource'] == resource and 'count' in item['operations']
                                        for item in matches))

            write_operations = sorted({operation for item in catalog
                                       if item['resource'] == resource and item['intent_mode'] == 'write'
                                       for operation in item.get('operations') or []})
            for operation in write_operations:
                verb = {'create': '新增', 'update': '修改', 'delete': '删除'}.get(operation)
                if not verb:
                    continue
                with self.subTest(resource=resource, action=operation):
                    matches = project_mcp_service.match_capabilities(verb + label, limit=100)
                    self.assertTrue(any(item['resource'] == resource and operation in item['operations']
                                        for item in matches))

    def test_semantic_matrix_covers_enabled_workflow_actions(self):
        verbs = {
            'approve': '审批通过', 'reject': '驳回', 'submit': '提交',
            'publish': '发布', 'withdraw': '撤回', 'stock': '执行入库',
        }
        for capability in project_mcp_service.get_capability_catalog():
            for operation in capability.get('operations') or []:
                verb = verbs.get(operation)
                if not verb or capability['intent_mode'] != 'write':
                    continue
                query = verb + capability['label']
                with self.subTest(capability=capability['id'], query=query):
                    matches = project_mcp_service.match_capabilities(query, limit=100)
                    self.assertTrue(any(item['id'] == capability['id'] for item in matches))
