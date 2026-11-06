from unittest import TestCase
from unittest.mock import Mock, patch

from .services import RecruitmentPipelineService
from .views import SendInterviewInvitationView


class RecruitmentPipelineServiceTests(TestCase):
    @patch.object(RecruitmentPipelineService, '_log')
    @patch.object(RecruitmentPipelineService, 'get_stage_config', return_value='manual')
    def test_advance_stage_moves_pipeline_to_next_stage(self, _mock_config, mock_log):
        pipeline = Mock(current_stage='resume_received')

        next_stage = RecruitmentPipelineService.advance_stage(pipeline)

        self.assertEqual(next_stage, 'ai_matching')
        self.assertEqual(pipeline.current_stage, 'ai_matching')
        self.assertEqual(pipeline.stage_result, 'pending')
        pipeline.save.assert_called_once_with(
            update_fields=['current_stage', 'stage_result', 'updated_at']
        )
        self.assertEqual(mock_log.call_count, 2)
        self.assertIn('AI匹配评分', mock_log.call_args_list[-1].args[-1])


class InterviewNotificationTests(TestCase):
    def _report(self, email='candidate@example.com', phone='13800000000'):
        position = Mock(title='研发工程师')
        resume = Mock(candidate_email=email, candidate_phone=phone, position=position)
        return Mock(resume=resume)

    @patch('django.core.mail.send_mail', return_value=1)
    def test_email_invitation_uses_configured_mail_backend(self, send_mail):
        invitation = Mock(notification_type='email', message_content='请参加面试')

        result = SendInterviewInvitationView()._send_notification(
            invitation, self._report()
        )

        self.assertTrue(result)
        send_mail.assert_called_once()

    def test_sms_invitation_does_not_claim_success_without_gateway(self):
        invitation = Mock(notification_type='sms')
        invitation.get_notification_type_display.return_value = '短信'

        self.assertFalse(
            SendInterviewInvitationView()._send_notification(
                invitation, self._report(email='')
            )
        )

