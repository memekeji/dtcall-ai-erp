import logging
import os
import uuid
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, get_object_or_404
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, DetailView, TemplateView, View
from django.urls import reverse_lazy
from django.contrib import messages
from django.http import JsonResponse, HttpResponse, HttpResponseRedirect, StreamingHttpResponse
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
import json

from ..services.workflow_service import WorkflowService
from ..services import chat_attachments
from ..services.business_feedback import record_business_ai_feedback
from ..services.operation_service import operation_service
from ..services.rollback_service import rollback_service
from ..services.enterprise_agents import enterprise_agent_service

from ..models import (
    AIModelConfig,
    AIWorkflow,
    AIChat,
    AIChatMessage,
    AIOperation,
    AIKnowledgeBase,
    AIKnowledgeItem,
    AIKnowledgeVector,
    AISalesStrategy,
    AIIntentRecognition,
    AIEmotionAnalysis,
    AIComplianceRule,
    AIActionTrigger,
    AILog
)
from ..forms import (
    AIModelConfigForm,
    AIWorkflowForm,
    AIKnowledgeBaseForm,
    AIKnowledgeItemForm,
    AISalesStrategyForm,
    AIIntentRecognitionForm,
    AIEmotionAnalysisForm,
    AIComplianceRuleForm,
    AIActionTriggerForm
)
from ..utils.ai_client import AIClient, AIClientError
from ..utils.tts_service import LocalTTSService, TTSError
from ..services.enhanced_intent_service import enhanced_intent_service
from apps.common.cache_service import CacheManager
from ..services.complete_node_config import (
    get_node_full_config,
    get_all_node_configs,
    get_nodes_by_category
)


def invalidate_ai_model_runtime_cache(model_id=None):
    CacheManager.invalidate_ai_related(model_id=model_id)
    try:
        from apps.ai.utils.ai_config_manager import get_ai_config_manager
        get_ai_config_manager().refresh_configs()
    except Exception as exc:
        logging.getLogger(__name__).warning(f"刷新AI配置缓存失败: {exc}")


def normalize_confirmable_operation_payload(payload):
    if not isinstance(payload, dict):
        return payload

    task = payload.get('task')
    if not isinstance(task, dict):
        return payload

    if task.get('execution_status') in {'executed', 'cancelled', 'rolled_back'}:
        return payload

    action = str(payload.get('action') or task.get('action') or '').lower()
    intent_type = str(payload.get('intent_type') or task.get('intent_type') or '')
    if action not in enhanced_intent_service.MUTATING_ACTIONS and intent_type not in {'DATA_CREATE', 'DATA_UPDATE', 'DATA_DELETE'}:
        return payload

    confirmation = dict(payload.get('confirmation') or {})
    operation_id = task.get('operation_id') or payload.get('operation_id')
    token = task.get('confirmation_token') or confirmation.get('token')
    if not operation_id or not token:
        return payload

    task_title = task.get('title') or '业务操作'
    notice_action = action or task.get('action') or 'create'
    safety_notice = (task.get('safety_notice') if task.get('execution_mode') in {'mcp_preview', 'batch_mcp_preview'}
                     else enhanced_intent_service._get_business_safety_notice(notice_action))
    message_text = (payload.get('message') if task.get('execution_mode') in {'mcp_preview', 'batch_mcp_preview'}
                    else f'已识别到{task_title}意图。{safety_notice}')
    confirm_option = {
        'text': '确认并执行',
        'intent': task.get('intent_type') or intent_type or 'AI_CHAT',
        'action': 'confirm_operation',
        'operation_id': operation_id,
        'token': token,
        'enabled': True,
    }
    cancel_option = {
        'text': '取消操作',
        'intent': 'AI_CHAT',
        'action': 'cancel',
        'enabled': True,
    }

    normalized = dict(payload)
    task_payload = dict(task)
    task_payload.update({
        'operation_id': operation_id,
        'confirmation_token': token,
        'confirmation_message': message_text,
        'message': message_text,
        'safety_notice': safety_notice,
        'options': [confirm_option, cancel_option],
    })
    confirmation.update({
        'required': True,
        'token': token,
        'message': message_text,
    })
    normalized.update({
        'task': task_payload,
        'options': [confirm_option, cancel_option],
        'operation_id': operation_id,
        'requires_confirmation': True,
        'confirmation': confirmation,
        'message': message_text,
        'ai_message': message_text,
    })
    return normalized



logger = logging.getLogger('apps.ai.views')
