from unittest import TestCase
from unittest.mock import Mock, patch

from .services import RecruitmentPipelineService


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

