import asyncio
import ast
import json
from pathlib import Path
import socket
import httpx
from unittest.mock import patch

from django.test import SimpleTestCase


class WorkflowNodeSecurityTests(SimpleTestCase):
    def test_all_complete_node_schemas_are_json_serializable(self):
        from apps.ai.services.complete_node_config import get_all_node_configs, get_node_full_config

        for node_type in get_all_node_configs():
            with self.subTest(node_type=node_type):
                json.dumps(get_node_full_config(node_type))

    def test_outbound_nodes_reject_unsuccessful_responses(self):
        from apps.ai.processors.api_processor import APICallProcessor
        from apps.ai.processors.complete_node_processors import WebhookProcessor
        from apps.ai.processors.enhanced_processors import ParallelProcessor
        from apps.ai.processors.notification_processor import NotificationProcessor
        from apps.spider.connectors.http import SafeHttpClient

        url = 'https://example.com/endpoint'
        requests = []

        def transport(request):
            requests.append(request)
            return httpx.Response(302, headers={'location': '/next'})

        def factory(**kwargs):
            return SafeHttpClient(**kwargs, resolver=lambda host: ['93.184.216.34'], transport=transport)

        with patch('apps.ai.processors.safe_http.SafeHttpClient', side_effect=factory):
            self.assertFalse(APICallProcessor('api_call').execute({'url': url}, {})['success'])
            self.assertEqual(WebhookProcessor('webhook').execute({'webhook_url': url}, {})['status'], 'failed')
            parallel = ParallelProcessor('parallel').execute({'tasks': [{'task_config': {'url': url}}]}, {})
            self.assertEqual(parallel['failed_tasks'], 1)
            self.assertFalse(NotificationProcessor('notification').execute({
                'notification_type': 'webhook', 'webhook_config': {'url': url},
            }, {})['success'])
        self.assertEqual(len(requests), 4)

    def test_code_execution_nodes_do_not_run_inline_python(self):
        from apps.ai.processors.complete_node_processors import CodeBlockProcessor
        from apps.ai.processors.enhanced_processors import CodeExecutionProcessor

        code = "__import__('builtins').open('must-not-be-created', 'w')"
        with patch('builtins.open') as open_file:
            code_block = asyncio.run(CodeBlockProcessor('code_block').execute_async(
                {'language': 'python', 'code': code}, {}))
            code_execution = asyncio.run(CodeExecutionProcessor('code_execution').execute_async(
                {'code': code, 'sandbox_enabled': False}, {}))

        self.assertEqual(code_block['status'], 'failed')
        self.assertEqual(code_execution['code_execution_success'], False)
        open_file.assert_not_called()

    def test_node_array_schemas_have_real_unique_property_names(self):
        from apps.ai.services.complete_node_config import get_node_config_schema

        expected = {
            'workflow_trigger': ('input_parameters', {'name', 'type', 'description'}),
            'data_input': ('database_config', {'query', 'fields', 'parameters', 'timeout', 'limit'}),
            'http_request': ('auth_config', {'username', 'password', 'token', 'api_key', 'client_id'}),
            'qa_interaction': ('options', {'value', 'label'}),
        }
        for node_type, (field_name, property_names) in expected.items():
            with self.subTest(node_type=node_type, field=field_name):
                field = get_node_config_schema(node_type)[field_name]
                properties = field['properties']
                self.assertTrue(all(name.isidentifier() for name in properties))
                self.assertTrue(property_names <= properties.keys())

    def test_node_configuration_source_has_no_control_character_property_keys(self):
        source = Path(__file__).with_name('services').joinpath('complete_node_config.py')
        tree = ast.parse(source.read_text(encoding='utf-8'))
        invalid_keys = [
            key.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Dict)
            for key in node.keys
            if isinstance(key, ast.Constant)
            and isinstance(key.value, str)
            and any(ord(char) < 32 for char in key.value)
        ]
        self.assertEqual(invalid_keys, [])

    def test_node_configuration_source_has_no_duplicate_literal_dict_keys(self):
        source = Path(__file__).with_name('services').joinpath('complete_node_config.py')
        tree = ast.parse(source.read_text(encoding='utf-8'))
        duplicates = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            seen = set()
            for key in node.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    if key.value in seen:
                        duplicates.append((key.value, key.lineno))
                    seen.add(key.value)
        self.assertEqual(duplicates, [])

    def test_workflow_http_helper_rejects_private_dns_results(self):
        from apps.ai.processors.safe_http import request_public_url
        from apps.spider.connectors.base import SourceAccessRestricted

        private_record = (socket.AF_INET, socket.SOCK_STREAM, 0, '', ('127.0.0.1', 0))
        with patch('apps.spider.connectors.http.socket.getaddrinfo', return_value=[private_record]):
            with self.assertRaises(SourceAccessRestricted):
                request_public_url('GET', 'https://example.com/internal')

    def test_workflow_and_data_input_http_nodes_use_safe_url_validation(self):
        from apps.ai.processors.complete_node_processors import HttpRequestProcessor
        from apps.ai.processors.data_processor import DataInputProcessor
        from apps.spider.connectors.base import SourceAccessRestricted

        private_record = (socket.AF_INET, socket.SOCK_STREAM, 0, '', ('10.0.0.8', 0))
        with patch('apps.spider.connectors.http.socket.getaddrinfo', return_value=[private_record]):
            request_result = asyncio.run(HttpRequestProcessor('http_request').execute_async(
                {'url': 'https://example.com/internal', 'method': 'GET'}, {}))
            self.assertEqual(request_result['status'], 'failed')
            with self.assertRaises(SourceAccessRestricted):
                DataInputProcessor('data_input')._read_api_data({
                    'api_config': {'api_url': 'https://example.com/internal', 'method': 'GET'},
                })

    def test_workflow_http_helper_preserves_status_and_elapsed_without_redirects(self):
        from apps.ai.processors.safe_http import request_public_url
        from apps.spider.connectors.http import SafeHttpClient

        requests = []

        def factory(**kwargs):
            return SafeHttpClient(
                **kwargs,
                resolver=lambda hostname: ['93.184.216.34'],
                transport=lambda request: requests.append(request) or httpx.Response(
                    503, content=b'busy'
                ),
            )

        with patch('apps.ai.processors.safe_http.SafeHttpClient', side_effect=factory):
            result = request_public_url('GET', 'https://example.com/health')

        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.content, b'busy')
        self.assertGreaterEqual(result.elapsed.total_seconds(), 0)
        self.assertEqual(len(requests), 1)
        self.assertEqual(str(requests[0].url), 'https://93.184.216.34/health')
