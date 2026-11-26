from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.ai.models import AIOperation
from apps.ai.services.mcp_runtime import ProjectMCPRuntime
from apps.ai.services.operation_service import operation_service
from apps.personal.models import PersonalNote as Note


class BatchOperationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='batch-owner')
        self.other = get_user_model().objects.create_user(username='batch-other')
        self.notes = [Note.objects.create(user=self.user, title=f'note-{i}', content='before') for i in range(3)]
        self.module = patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True)
        self.module.start()
        self.addCleanup(self.module.stop)

    def prepare(self):
        payload = ProjectMCPRuntime().call_tool(self.user, 'business_batch_prepare', {
            'resource': 'personal_note', 'operation': 'update',
            'object_ids': [note.pk for note in self.notes], 'changes': {'content': 'after'},
        })
        self.assertTrue(payload['success'], payload)
        self.assertEqual(len(payload['task']['batch_items']), 3)
        return operation_service.create_preview_operation(self.user, None, None, None, payload)

    def test_only_selected_rows_execute_and_token_cannot_be_replayed(self):
        operation = self.prepare()
        self.assertEqual(Note.objects.filter(content='after').count(), 0)
        result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                     selected_keys=['1', '3'])
        self.assertTrue(result['success'], result)
        self.assertEqual(list(Note.objects.order_by('pk').values_list('content', flat=True)), ['after', 'before', 'after'])
        replay = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                     selected_keys=['2'])
        self.assertFalse(replay['success'])

    def test_empty_unknown_duplicate_and_missing_selection_do_not_write(self):
        operation = self.prepare()
        for selected in (None, [], ['999'], ['1', '1'], 'all', [True]):
            with self.subTest(selected=selected):
                result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                             selected_keys=selected)
                self.assertFalse(result['success'])
        self.assertEqual(Note.objects.filter(content='after').count(), 0)
        operation.refresh_from_db()
        self.assertEqual(operation.status, 'preview')

    def test_changed_selected_record_rolls_back_entire_batch(self):
        operation = self.prepare()
        Note.objects.filter(pk=self.notes[1].pk).update(content='changed')
        result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                     selected_keys=['1', '2'])
        self.assertFalse(result['success'])
        self.assertEqual(Note.objects.filter(content='after').count(), 0)

    def test_unselected_changed_record_does_not_block_selected_rows(self):
        operation = self.prepare()
        Note.objects.filter(pk=self.notes[1].pk).update(content='changed')
        result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                     selected_keys=['1', '3'])
        self.assertTrue(result['success'], result)

    def test_foreign_record_cannot_enter_batch(self):
        note = Note.objects.create(user=self.other, title='private', content='secret')
        result = ProjectMCPRuntime().call_tool(self.user, 'business_batch_prepare', {
            'resource': 'personal_note', 'operation': 'update',
            'object_ids': [self.notes[0].pk, note.pk], 'changes': {'content': 'after'},
        })
        self.assertFalse(result['success'])
        self.assertEqual(Note.objects.filter(content='after').count(), 0)

    def test_another_user_cannot_confirm_batch(self):
        operation = self.prepare()
        with self.assertRaises(AIOperation.DoesNotExist):
            operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.other, selected_keys=['1'])

    def test_all_selection_is_explicit_and_audited(self):
        operation = self.prepare()
        result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                     selected_keys=['1', '2', '3'])
        self.assertTrue(result['success'], result)
        operation.refresh_from_db()
        self.assertEqual(operation.result_summary['selected_keys'], ['1', '2', '3'])
        self.assertEqual(Note.objects.filter(content='after').count(), 3)

    def test_batch_cannot_claim_snapshot_rollback_without_child_changes(self):
        from apps.ai.services.rollback_service import rollback_service
        operation = self.prepare()
        self.assertTrue(operation_service.confirm_operation(operation.pk, operation.confirmation_token,
                                                            self.user, selected_keys=['1'])['success'])
        result = rollback_service.rollback_operation(operation.pk, self.user)
        self.assertFalse(result['success'])
        operation.refresh_from_db()
        self.assertEqual(operation.status, 'executed')

    def test_permission_revocation_and_expiration_block_confirmation(self):
        from django.utils import timezone
        from datetime import timedelta
        operation = self.prepare()
        with patch('apps.ai.services.mcp_runtime.project_mcp_runtime.capabilities', return_value=[]):
            result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                         selected_keys=['1'])
        self.assertFalse(result['success'])
        operation.confirmation.expires_at = timezone.now() - timedelta(seconds=1)
        operation.confirmation.save(update_fields=['expires_at'])
        self.assertFalse(operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                             selected_keys=['1'])['success'])
        self.assertEqual(Note.objects.filter(content='after').count(), 0)

    def test_midway_business_failure_rolls_back_children_and_writes(self):
        from apps.ai.services.action_gateway import AIActionGateway
        execute = AIActionGateway.execute_confirmed_action
        operation = self.prepare()
        count = [0]
        def failing(gateway, child, user):
            count[0] += 1
            return execute(gateway, child, user) if count[0] == 1 else {'success': False, 'message': 'business rejected'}
        with patch.object(AIActionGateway, 'execute_confirmed_action', new=failing):
            result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user,
                                                         selected_keys=['1', '2'])
        self.assertFalse(result['success'])
        self.assertEqual(Note.objects.filter(content='after').count(), 0)
        self.assertEqual(AIOperation.objects.count(), 1)

    def test_confirmation_endpoint_forwards_only_selection_not_client_changes(self):
        import json
        from django.test import RequestFactory
        from apps.ai.views import AIConfirmOperationView
        operation = self.prepare()
        request = RequestFactory().post('/ai/operation/confirm/', data=json.dumps({
            'operation_id': operation.pk, 'token': operation.confirmation_token,
            'selected_keys': ['2'], 'changes': {'content': 'tampered'},
        }), content_type='application/json')
        request.user = self.user
        result = AIConfirmOperationView.as_view()(request)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(list(Note.objects.order_by('pk').values_list('content', flat=True)), ['before', 'after', 'before'])

    def test_query_candidates_cannot_silently_drop_a_page(self):
        runtime = ProjectMCPRuntime()
        original = runtime.call_tool
        def call(user, name, arguments):
            if name == 'business_query':
                return {'success': True, 'data': {'items': [{'id': n.pk} for n in self.notes], 'total': 101}}
            return original(user, name, arguments)
        with patch.object(runtime, 'call_tool', side_effect=call):
            result = runtime.call_tool(self.user, 'business_batch_prepare', {
                'resource': 'personal_note', 'operation': 'delete', 'filters': {},
            })
        self.assertFalse(result['success'])
        self.assertIn('100', result['message'])

    def test_model_that_only_requests_batch_fields_is_prompted_to_prepare_selection_list(self):
        from apps.ai.services.mcp_assistant import mcp_assistant
        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'schema', 'type': 'function', 'function': {'name': 'business_action_schema',
                'arguments': {'resource': 'personal_note', 'operation': 'update'}}}]},
            {'content': '请提供object_ids和changes。'},
            {'tool_calls': [{'id': 'batch', 'type': 'function', 'function': {'name': 'business_batch_prepare',
                'arguments': {'resource': 'personal_note', 'operation': 'update',
                              'object_ids': [note.pk for note in self.notes],
                              'changes': {'content': 'selected'}}}}]},
        ]
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config',
                   return_value={'model_name': 'test-batch-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client):
            result = mcp_assistant.process(self.user, '批量把个人笔记ID 1、2、3内容改为selected')
        self.assertTrue(result.get('requires_confirmation'), result)
        self.assertEqual(client.tool_completion.call_count, 3)
        self.assertEqual(Note.objects.filter(content='selected').count(), 0)
