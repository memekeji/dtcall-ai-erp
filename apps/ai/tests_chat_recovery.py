import uuid
from io import BytesIO
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from apps.ai.models import AIChat, AIChatMessage
from apps.ai.views import AIChatStreamView


@override_settings(MIDDLEWARE=[
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
])
class ChatRecoveryTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='recovery-owner')
        self.chat = AIChat.objects.create(user=self.user, session_id='recovery')
        self.request_id = uuid.uuid4()
        self.records = AIChatStreamView()._begin_chat_stream_turn(
            self.user, self.chat.pk, '请提交日报', self.request_id)
        self.client.force_login(self.user)
        self.url = f'/ai/chat/request/{self.request_id}/'

    def test_saved_reply_can_be_recovered_by_request_even_before_first_event(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['chat_id'], self.chat.pk)
        self.assertEqual(response.json()['state'], 'pending')
        self.assertEqual(response['Cache-Control'], 'no-store')

    def test_completed_reply_recovers_structured_form_without_reexecuting_model(self):
        reply = self.records[2]
        reply.content = '请补充接收人'
        reply.runtime_payload = {**reply.runtime_payload, 'stream_state': 'completed',
                                 'task': {'type': 'business_handoff', 'execution_mode': 'input_form',
                                          'input_message_id': reply.pk, 'input_fields': {'reviewer': {'type': 'integer'}}}}
        reply.save()
        with patch('apps.ai.views.enhanced_intent_service.stream_user_request') as model:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['state'], 'completed')
        self.assertEqual(response.json()['reply']['content'], reply.content)
        self.assertEqual(response.json()['reply']['task']['input_message_id'], reply.pk)
        self.assertEqual(AIChatMessage.objects.filter(chat=self.chat).count(), 2)
        model.assert_not_called()

    def test_another_user_cannot_read_request_status_or_content(self):
        other = get_user_model().objects.create_user(username='recovery-other')
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_interrupted_turn_is_not_reported_as_pending(self):
        stream = AIChatStreamView()._stream_chat_events(
            self.user, self.chat.pk, '请提交日报', saved_records=self.records)
        next(stream)
        stream.close()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['state'], 'interrupted')

    @patch('apps.ai.models.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-vision'})
    @patch('apps.ai.utils.ai_client.AIClient.from_config')
    def test_send_image_and_document_and_reload_private_preview(self, client_factory, _config):
        buffer = BytesIO()
        Image.new('RGB', (8, 8), 'blue').save(buffer, 'PNG')
        model = Mock()
        client_factory.return_value = model
        model.chat_completion.return_value = '附件已分析'
        response = self.client.post('/ai/chat/stream/', {
            'chat_id': self.chat.pk,
            'attachments': [SimpleUploadedFile('测试.png', buffer.getvalue()),
                            SimpleUploadedFile('资料.txt', '本地业务资料'.encode())],
        }, HTTP_ACCEPT='text/event-stream')
        self.assertEqual(response.status_code, 200)
        self.assertIn('附件已分析', b''.join(response.streaming_content).decode())
        parts = model.chat_completion.call_args.kwargs['messages'][-1]['content']
        self.assertIn('本地业务资料', parts[0]['text'])
        self.assertTrue(parts[1]['image_url']['url'].startswith('data:image/jpeg;base64,'))
        history = self.client.get(f'/ai/chat/{self.chat.pk}/', HTTP_X_REQUESTED_WITH='XMLHttpRequest').json()
        attachments = next(message['attachments'] for message in history['messages'] if 'attachments' in message)
        self.assertEqual(set(attachments[0]), {'name', 'size', 'image_url'})
        image = self.client.get(attachments[0]['image_url'])
        self.assertEqual(image['Content-Type'], 'image/jpeg')
        self.assertEqual(image['Cache-Control'], 'private, no-store')
        self.client.force_login(get_user_model().objects.create_user(username='attachment-outsider'))
        self.assertEqual(self.client.get(attachments[0]['image_url']).status_code, 404)

    def test_invalid_image_does_not_create_turn(self):
        response = self.client.post('/ai/chat/stream/', {
            'chat_id': self.chat.pk,
            'attachments': SimpleUploadedFile('not-an-image.png', b'not a PNG'),
        }, HTTP_ACCEPT='text/event-stream')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.chat.messages.count(), 2)

    @patch('apps.ai.services.chat_attachments.answer_attachments')
    def test_multipart_with_only_file_creates_a_turn(self, answer):
        answer.return_value = {'success': True, 'message': 'attachment analyzed'}
        response = self.client.post('/ai/chat/stream/', {
            'attachments': SimpleUploadedFile('notes.txt', b'attachment text'),
        }, HTTP_ACCEPT='text/event-stream')
        self.assertIn(b'attachment analyzed', b''.join(response.streaming_content))
        self.assertEqual(answer.call_args.args[1][0]['text'], 'attachment text')

    @patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True)
    @patch('apps.ai.services.permission_guard.user_has_permission', return_value=True)
    def test_latest_disk_preview_uses_only_authorized_files(self, _permission, _enabled):
        from apps.disk.models import DiskFile

        item = DiskFile.objects.create(owner=self.user, name='我的.png', original_name='我的.png', file_path='test.png')
        other = get_user_model().objects.create_user(username='disk-file-owner')
        DiskFile.objects.create(owner=other, name='私有.png', original_name='私有.png', file_path='private.png')
        response = self.client.post('/ai/chat/stream/', {'chat_id': self.chat.pk, 'message': '预览网盘最新文件'})
        self.assertIn('event: done', b''.join(response.streaming_content).decode())
        card = self.chat.messages.order_by('-pk').first().runtime_payload['components'][0]
        self.assertEqual(card['name'], item.name)
        self.assertEqual(card['thumbnail'], f'/disk/image/thumbnail/{item.pk}/')
