"""
意图识别服务（已重构）
使用新的 AI 意图分类器替代旧的关键词匹配方式
"""

import logging
from typing import Dict, Any
from django.contrib.auth.models import User
from apps.ai.services.ai_intent_classifier import ai_intent_classifier
from apps.ai.services.enhanced_intent_service import enhanced_intent_service
from apps.ai.services.intent_optimization_service import intent_optimization_service

logger = logging.getLogger(__name__)


# 向后兼容的常量定义
INTENT_TYPES = {
    'DATA_QUERY': 'data_query',
    'DATA_CREATE': 'data_create',
    'DATA_UPDATE': 'data_update',
    'KNOWLEDGE_BASE': 'knowledge_base',
    'AI_CHAT': 'ai_chat'
}

CONFIDENCE_THRESHOLDS = {
    'HIGH': 0.85,
    'MEDIUM': 0.65,
    'LOW': 0.40,
    'FAIL': 0.40
}


class IntentRecognitionService:
    """
    意图识别服务类（重构版）
    基于 AI 大模型的意图识别，不猜测失败请求
    """

    def __init__(self):
        self.classifier = ai_intent_classifier
        self.enhanced_service = enhanced_intent_service
        self.optimization_service = intent_optimization_service

    def recognize_intent(self, user: User, query: str) -> Dict[str, Any]:
        """
        识别用户意图（兼容旧接口）

        Args:
            user: 当前用户
            query: 用户查询文本

        Returns:
            Dict[str, Any]: 意图识别结果
        """
        try:
            result = self.classifier.classify_intent(user, query)

            old_format = {
                'intent': self._convert_intent(result.get('intent', 'AI_CHAT')),
                'intent_type': self._convert_intent(result.get('intent', 'AI_CHAT')),
                'raw_intent': result.get('intent', 'AI_CHAT'),
                'intent_result': result,
                'confidence': result.get('confidence', 0.0),
                'entities': result.get('entities', {}),
                'requires_confirmation': result.get('requires_confirmation', False),
                'fallback_options': result.get('fallback_options', []),
                'action': result.get('action'),
                'data_type': result.get('data_type'),
                'time_range': result.get('time_range'),
                'status': result.get('status'),
                'customer_name': result.get('customer_name'),
                'source': result.get('source'),
                'ai_available': result.get('ai_available', False),
                'model_provider': result.get('model_provider'),
                'model_name': result.get('model_name'),
                'reasoning': result.get('reasoning', ''),
            }

            self.optimization_service.log_recognition(
                user=user,
                query=query,
                recognition_result=result,
                is_correct=True
            )

            logger.info(
                f"意图识别成功：query={query[:50]}, intent={result.get('intent')}, "
                f"confidence={result.get('confidence', 0):.2f}")

            return old_format

        except Exception as e:
            logger.error(f"意图识别失败：{str(e)}")
            return self._create_error_result(query)

    def _convert_intent(self, new_intent: str) -> str:
        """将新意图类型转换为旧格式"""
        mapping = {
            'DATA_QUERY': 'data_query',
            'DATA_CREATE': 'data_create',
            'DATA_UPDATE': 'data_update',
            'DATA_DELETE': 'data_delete',
            'KNOWLEDGE_BASE': 'knowledge_base',
            'AI_CHAT': 'ai_chat',
            'UI_ACTION': 'ui_action'
        }
        return mapping.get(new_intent)

    def _create_error_result(self, query: str) -> Dict[str, Any]:
        """创建错误结果"""
        return {
            'intent': None,
            'intent_type': None,
            'source': 'unavailable',
            'ai_available': False,
            'message': 'AI 意图识别失败，请检查模型配置后重试',
            'confidence': 0.0,
            'entities': {},
            'requires_confirmation': False,
            'fallback_options': []
        }

    def _handle_ai_chat(self, user: User, message: str) -> Dict[str, Any]:
        """
        处理 AI 对话（兼容旧接口）
        使用增强服务处理
        """
        return self.enhanced_service.process_user_request(user, message)

    def process_request(
            self,
            user: User,
            query: str,
            chat_id: int | None = None,
            context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        处理用户请求（推荐使用）

        Args:
            user: 当前用户
            query: 用户查询文本

        Returns:
            Dict[str, Any]: 处理结果
        """
        return self.enhanced_service.process_user_request(user, query, chat_id=chat_id, context=context)


intent_recognition_service = IntentRecognitionService()
