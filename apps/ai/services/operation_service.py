from __future__ import annotations

import logging
import json
import secrets
from datetime import timedelta

from django.db import transaction
from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone

from apps.ai.models import AIOperation, AIOperationChangeSet, AIOperationConfirmation
from apps.ai.services.action_gateway import AIActionGateway

logger = logging.getLogger(__name__)


class AIOperationService:
    @transaction.atomic
    def create_preview_operation(self, user, chat, user_message, ai_message, payload):
        action_plan = payload.get('action_plan')
        confirmation = payload.get('confirmation') or {}
        if not action_plan or not confirmation.get('required'):
            return None

        token = secrets.token_urlsafe(16)
        operation = AIOperation.objects.create(
            user=user,
            chat=chat,
            user_message=user_message,
            ai_message=ai_message,
            operation_type=action_plan.get('operation', ''),
            resource_type=action_plan.get('resource', ''),
            status='preview',
            preview_payload=action_plan,
            confirmed_payload={},
            confirmation_token=token,
            requires_confirmation=True,
        )
        AIOperationConfirmation.objects.create(
            operation=operation,
            token=token,
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        return operation

    def confirm_operation(self, operation_id, token, user, selected_keys=None):
        from apps.ai.services.mcp_runtime import active_user, locked_record_version, module_enabled, project_mcp_runtime

        if not active_user(user):
            return {'success': False, 'message': '当前登录用户不可执行操作'}
        with transaction.atomic():
            operation = AIOperation.objects.select_for_update().get(id=operation_id, user=user)
            confirmation = operation.confirmation

            if confirmation.token != token:
                return {
                    'success': False,
                    'message': '确认令牌无效',
                }

            if confirmation.is_used or operation.status != 'preview':
                return {
                    'success': False,
                    'message': '该操作已处理，无法再次确认',
                }
            expires_at = confirmation.expires_at
            if expires_at and expires_at <= timezone.now():
                return {
                    'success': False,
                    'message': '确认令牌已过期，请重新发起操作',
                }
            context = operation.preview_payload.get('context') or {}
            if context.get('execution_source') == 'batch_mcp':
                from apps.ai.services.batch_operations import confirm_batch
                result = confirm_batch(self, operation, confirmation, user, selected_keys)
                if result.get('success') and operation.ai_message_id:
                    result['related_parent_id'] = operation.ai_message_id
                return result
            native_context = context if context.get('execution_source') == 'native_mcp' else {}
            if context.get('analysis_task_id'):
                from apps.ai.services.enterprise_agents import enterprise_agent_service
                try:
                    enterprise_agent_service.check_business_operation(user, operation)
                except (PermissionError, ValueError, ObjectDoesNotExist) as exc:
                    return {'success': False, 'message': str(exc)}
            module_resource = native_context.get('native_operation', '').split('.', 1)[0].split('_', 1)[0] if native_context else operation.preview_payload.get('resource', '')
            if not module_enabled(module_resource):
                return {'success': False, 'message': '业务模块已停用，请重新查询后再试'}
            if context.get('report_reviewer_id') and not any(
                    item['resource'] == 'work_report' and item['intent_mode'] == 'write' and 'submit' in item['operations']
                    for item in project_mcp_runtime.capabilities(user)):
                return {'success': False, 'message': '当前用户已无权提交汇报'}
            if context.get('execution_source') == 'mcp' and not any(
                    item['intent_mode'] == 'write' and item['resource'] == context.get('mcp_resource')
                    and operation.operation_type in item['operations']
                    for item in project_mcp_runtime.capabilities(user)):
                return {'success': False, 'message': '当前权限或业务能力已变化，请重新发起操作'}
            if native_context and not any(
                    item['resource'] == f"native:{native_context.get('native_operation')}"
                    for item in project_mcp_runtime.capabilities(user)):
                return {'success': False, 'message': '当前权限或业务能力已变化，请重新发起操作'}
            if (context.get('execution_source') == 'mcp' and operation.operation_type != 'create') or native_context:
                versions = context.get('record_versions') or []
                try:
                    unchanged = (bool(versions) or bool(native_context and not context.get('requires_target'))) and all(
                        locked_record_version(record) == record['version'] for record in versions)
                except (ObjectDoesNotExist, ValueError):
                    unchanged = False
                if not unchanged:
                    return {'success': False, 'message': '目标记录已变化或不存在，请重新查询并生成预览后确认'}

            confirmation.is_used = True
            confirmation.confirmed_by = user
            confirmation.confirmed_at = timezone.now()
            confirmation.save(update_fields=['is_used', 'confirmed_by', 'confirmed_at'])

            operation.status = 'confirmed'
            operation.confirmed_payload = dict(operation.preview_payload or {})
            operation.save(update_fields=['status', 'confirmed_payload', 'updated_at'])

            gateway = AIActionGateway()
            # Roll back partial database writes even when an adapter returns a failure.
            try:
                with transaction.atomic():
                    gateway_result = gateway.execute_confirmed_action(operation, user)
                    if not gateway_result.get('success'):
                        transaction.set_rollback(True)
            except Exception:
                logger.exception('AI operation %s failed', operation.id)
                gateway_result = {'success': False, 'message': '操作执行失败，数据库变更已撤销，请重新查询后再试'}
            success = bool(gateway_result.get('success'))
            operation.result_summary = json.loads(json.dumps(gateway_result, cls=DjangoJSONEncoder))
            for index, item in enumerate(gateway_result.get('change_set', []) if success else [], start=1):
                AIOperationChangeSet.objects.create(
                    operation=operation,
                    sequence=index,
                    app_label=item.get('app_label', ''),
                    model_name=item.get('model_name', ''),
                    object_pk=str(item.get('object_pk', '')),
                    change_type=item.get('change_type', 'update'),
                    before_snapshot=json.loads(json.dumps(item.get('before_snapshot'), cls=DjangoJSONEncoder)),
                    after_snapshot=json.loads(json.dumps(item.get('after_snapshot'), cls=DjangoJSONEncoder)),
                    changed_fields=item.get('changed_fields', []),
                    is_rollback_supported=item.get('is_rollback_supported', True) and (operation.confirmed_payload.get('context') or {}).get('execution_source') not in {'mcp', 'native_mcp'},
                    rollback_metadata=item.get('rollback_metadata', {}),
                )

            operation.status = 'executed' if success else 'failed'
            update_fields = ['status', 'updated_at', 'result_summary']
            if success:
                operation.executed_at = timezone.now()
                update_fields.append('executed_at')
            operation.save(update_fields=update_fields)
        return {
            'success': success,
            'message': gateway_result.get('message', ''),
            'operation_id': operation.id,
            'can_rollback': success and any(item.get('is_rollback_supported', True) for item in gateway_result.get('change_set', [])) and (operation.confirmed_payload.get('context') or {}).get('execution_source') not in {'mcp', 'native_mcp'},
            'gateway_result': gateway_result,
            'related_parent_id': getattr(operation, 'ai_message_id', None) if success else None,
        }

    def match_pending_operation_command(self, message: str):
        normalised = (message or "").strip()
        if not normalised:
            return None
        exact_confirm = {"确认", "确认执行", "确定执行", "确认提交", "执行吧", "就这么办"}
        exact_cancel = {"取消", "不要了", "算了", "不执行", "撤回", "不了", "别执行", "停下", "中止", "停止", "撤销"}
        exact_rollback = {"回退", "撤销上一步", "回滚", "回退刚才", "撤销刚才"}
        if normalised in exact_confirm:
            return "confirm"
        if normalised in exact_cancel:
            return "cancel"
        if normalised in exact_rollback:
            return "rollback"
        if len(normalised) <= 20:
            if any(kw in normalised for kw in ["取消操作", "取消吧", "不要执行", "别执行", "算了吧"]):
                return "cancel"
            if any(kw in normalised for kw in ["回退", "回滚", "撤销"]):
                return "rollback"
            if any(kw in normalised for kw in ["查", "看", "列表", "明细", "多少", "几个", "项目", "客户", "合同", "审批"]):
                return None
        return None

    def get_latest_preview_operation(self, user, chat_id=None):
        filters = {"user": user, "status": "preview"}
        if chat_id is not None:
            filters["chat_id"] = chat_id
        from apps.ai.models_operation import AIOperation
        return AIOperation.objects.filter(**filters).order_by("-created_at").first()

    def get_latest_executed_operation(self, user, chat_id=None):
        filters = {"user": user, "status": "executed"}
        if chat_id is not None:
            filters["chat_id"] = chat_id
        from apps.ai.models_operation import AIOperation
        return AIOperation.objects.filter(**filters).order_by("-executed_at", "-created_at").first()

    def cancel_operation(self, operation_id, token, user):
        with transaction.atomic():
            from apps.ai.models_operation import AIOperation
            operation = AIOperation.objects.select_for_update().select_related("confirmation").get(
                id=operation_id,
                user=user,
            )
            confirmation = operation.confirmation
            if confirmation.token != token:
                return {"success": False, "message": "确认令牌无效"}
            if getattr(confirmation, "is_used", False):
                return {"success": False, "message": "确认令牌已使用"}
            if operation.status != "preview":
                return {"success": False, "message": "该操作已处理，无法取消"}
            operation.status = "cancelled"
            operation.save(update_fields=["status", "updated_at"])
            return {
                "success": True,
                "message": "已取消上一步待确认操作，本次不会写入任何数据。",
                "operation_id": operation.id,
            }

operation_service = AIOperationService()
