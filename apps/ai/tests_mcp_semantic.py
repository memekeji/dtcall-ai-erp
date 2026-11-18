from unittest.mock import patch

from django.test import SimpleTestCase

from apps.ai.services.project_mcp_service import project_mcp_service


class ProjectMCPSemanticCoverageTests(SimpleTestCase):
    def test_every_declared_resource_label_is_discoverable(self):
        """每个业务资源都必须能由用户可见名称命中能力目录。"""
        for resource, metadata in project_mcp_service.RESOURCE_METADATA.items():
            with self.subTest(resource=resource):
                matches = project_mcp_service.match_capabilities('请查询' + metadata['label'])
                self.assertIn(resource, {item['resource'] for item in matches})

    def test_common_aliases_are_discoverable_for_every_resource(self):
        for resource, metadata in project_mcp_service.RESOURCE_METADATA.items():
            for alias in metadata.get('aliases') or []:
                with self.subTest(resource=resource, alias=alias):
                    matches = project_mcp_service.match_capabilities('查看' + alias)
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
