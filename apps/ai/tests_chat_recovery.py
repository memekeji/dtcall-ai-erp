import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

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
