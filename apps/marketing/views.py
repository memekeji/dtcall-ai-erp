import json
import uuid

from django.contrib.auth.mixins import (
    LoginRequiredMixin,
    PermissionRequiredMixin,
)
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.ai.models import AIModelConfig
from apps.marketing import channels  # noqa: F401
from apps.marketing.channels.base import HealthStatus, SendRequest
from apps.marketing.channels.registry import channel_registry
from apps.marketing.forms import (
    ChannelCredentialForm,
    JourneyStepForm,
    MarketingCampaignForm,
)
from apps.marketing.models import (
    ChannelCredential,
    ChannelWebhookEvent,
    ConversationThread,
    DeliveryAttempt,
    MarketingCampaign,
)
from apps.marketing.services.audience import build_audience_snapshot
from apps.marketing.services.credentials import store_credential
from apps.marketing.services.journey import campaign_metrics, start_campaign
from apps.spider.models import EnterpriseProfile


def _json_body(request):
    try:
        value = json.loads(request.body or "{}")
    except (TypeError, ValueError) as exc:
        raise ValidationError("请求正文必须是 JSON 对象。") from exc
    if not isinstance(value, dict):
        raise ValidationError("请求正文必须是 JSON 对象。")
    return value


def _form_errors(form):
    return {
        field: [str(message) for message in messages]
        for field, messages in form.errors.items()
    }


def _validation_message(exc):
    if hasattr(exc, "message_dict"):
        return exc.message_dict
    return {"__all__": list(getattr(exc, "messages", [str(exc)]))}


def serialize_credential(credential):
    return {
        "id": credential.pk,
        "name": credential.name,
        "channel": credential.channel,
        "provider": credential.provider,
        "status": credential.status,
        "masked_summary": credential.masked_summary,
        "capabilities": credential.capabilities,
        "last_verified_at": (
            credential.last_verified_at.isoformat()
            if credential.last_verified_at
            else None
        ),
        "last_live_test_at": (
            credential.last_live_test_at.isoformat()
            if credential.last_live_test_at
            else None
        ),
        "last_error": credential.last_error,
    }


def serialize_campaign(campaign):
    latest_snapshot = campaign.audience_snapshots.order_by("-version").first()
    return {
        "id": campaign.pk,
        "name": campaign.name,
        "objective": campaign.objective,
        "status": campaign.status,
        "target_definition": campaign.target_definition,
        "budget_amount": str(campaign.budget_amount),
        "daily_frequency_limit": campaign.daily_frequency_limit,
        "total_frequency_limit": campaign.total_frequency_limit,
        "audience_count": (
            latest_snapshot.member_count if latest_snapshot else 0
        ),
        "approved_at": (
            campaign.approved_at.isoformat() if campaign.approved_at else None
        ),
        "metrics": campaign_metrics(campaign),
    }


def serialize_delivery_attempt(attempt):
    return {
        "id": attempt.pk,
        "campaign_id": attempt.outreach_task.campaign_id,
        "task_id": attempt.outreach_task_id,
        "channel": attempt.credential.channel if attempt.credential else "",
        "attempt_number": attempt.attempt_number,
        "status": attempt.status,
        "provider_message_id": attempt.provider_message_id,
        "error_code": attempt.error_code,
        "error_category": attempt.error_category,
        "error_message": attempt.error_message,
        "created_at": attempt.created_at.isoformat(),
    }


def serialize_webhook_event(event):
    return {
        "id": event.pk,
        "provider_event_id": event.provider_event_id,
        "provider_message_id": event.provider_message_id,
        "event_type": event.event_type,
        "status": event.status,
        "signature_verified": event.signature_verified,
        "error": event.error,
        "created_at": event.created_at.isoformat(),
        "processed_at": (
            event.processed_at.isoformat() if event.processed_at else None
        ),
    }


class MarketingWorkbenchView(
    LoginRequiredMixin,
    PermissionRequiredMixin,
    TemplateView,
):
    template_name = "marketing/workbench.html"
    permission_required = "marketing.view_marketingcampaign"
    raise_exception = True


class DashboardDataView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "marketing.view_marketingcampaign"
    raise_exception = True

    def get(self, request):
        campaigns = MarketingCampaign.objects.order_by("-updated_at")[:50]
        credentials = ChannelCredential.objects.order_by("channel", "name")
        eligible_count = EnterpriseProfile.objects.filter(
            marketing_eligible=True,
            customer__belong_uid=0,
            customer__discard_time=0,
            customer__delete_time=0,
        ).count()
        ai_ready = AIModelConfig.objects.filter(is_active=True).exists()
        channel_ready = credentials.filter(
            status=ChannelCredential.Status.LIVE_VERIFIED
        ).exists()
        latest_attempt = DeliveryAttempt.objects.order_by(
            "-updated_at"
        ).first()
        attempts = DeliveryAttempt.objects.select_related(
            "outreach_task",
            "credential",
        ).order_by("-created_at")[:50]
        webhook_events = ChannelWebhookEvent.objects.order_by(
            "-created_at"
        )[:50]
        data = {
            "roles": [
                {"key": "research", "name": "企业研究", "ready": ai_ready},
                {"key": "scoring", "name": "客户评分", "ready": ai_ready},
                {"key": "content", "name": "内容生成", "ready": ai_ready},
                {
                    "key": "delivery",
                    "name": "渠道触达",
                    "ready": channel_ready,
                },
                {"key": "followup", "name": "回复跟进", "ready": ai_ready},
            ],
            "eligible_audience": eligible_count,
            "worker_last_activity": (
                latest_attempt.updated_at.isoformat()
                if latest_attempt
                else None
            ),
            "credentials": [
                serialize_credential(item) for item in credentials
            ],
            "campaigns": [serialize_campaign(item) for item in campaigns],
            "reply_classes": {
                key: ConversationThread.objects.filter(reply_class=key).count()
                for key in ConversationThread.ReplyClass.values
            },
            "webhook_failures": ChannelWebhookEvent.objects.filter(
                status__in=[
                    ChannelWebhookEvent.Status.FAILED,
                    ChannelWebhookEvent.Status.REJECTED,
                ]
            ).count(),
            "delivery_attempts": [
                serialize_delivery_attempt(item) for item in attempts
            ],
            "webhook_events": [
                serialize_webhook_event(item) for item in webhook_events
            ],
        }
        return JsonResponse({"code": 0, "msg": "", "data": data})


class CredentialListView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "marketing.view_channelcredential"
    raise_exception = True

    def get(self, request):
        items = ChannelCredential.objects.order_by("channel", "name")
        return JsonResponse(
            {"code": 0, "data": [serialize_credential(item) for item in items]}
        )

    def post(self, request):
        if not request.user.has_perm("marketing.add_channelcredential"):
            return JsonResponse({"code": 1, "msg": "无权配置渠道。"}, status=403)
        try:
            data = _json_body(request)
        except ValidationError as exc:
            return JsonResponse(
                {"code": 1, "msg": "请求无效", "errors": _validation_message(exc)},
                status=400,
            )
        form = ChannelCredentialForm(data)
        if not form.is_valid():
            return JsonResponse(
                {"code": 1, "msg": "渠道配置无效", "errors": _form_errors(form)},
                status=400,
            )
        values = form.cleaned_data
        try:
            with transaction.atomic():
                credential = ChannelCredential.objects.create(
                    name=values["name"],
                    channel=values["channel"],
                    provider=values["provider"],
                    created_by=request.user,
                )
                store_credential(credential, values["payload"])
        except ImproperlyConfigured as exc:
            return JsonResponse({"code": 1, "msg": str(exc)}, status=503)
        return JsonResponse(
            {
                "code": 0,
                "msg": "渠道配置已加密保存",
                "data": serialize_credential(credential),
            },
            status=201,
        )


class CredentialValidateView(
    LoginRequiredMixin,
    PermissionRequiredMixin,
    View,
):
    permission_required = "marketing.change_channelcredential"
    raise_exception = True

    def post(self, request, pk):
        credential = ChannelCredential.objects.filter(pk=pk).first()
        if credential is None:
            return JsonResponse({"code": 1, "msg": "渠道配置不存在。"}, status=404)
        try:
            adapter = channel_registry.build(
                credential.provider,
                credential=credential,
            )
            result = adapter.health_check()
            status_map = {
                HealthStatus.CONFIGURATION_VALID: (
                    ChannelCredential.Status.CONFIGURATION_VALID
                ),
                HealthStatus.LIVE_VERIFIED: (
                    ChannelCredential.Status.LIVE_VERIFIED
                ),
                HealthStatus.FAILED: ChannelCredential.Status.ERROR,
            }
            credential.status = status_map[result.status]
            credential.last_verified_at = timezone.now()
            credential.last_error = "" if result.ready else result.message
            credential.capabilities = sorted(
                capability.value for capability in adapter.capabilities
            )
            credential.save(
                update_fields={
                    "status",
                    "last_verified_at",
                    "last_error",
                    "capabilities",
                    "updated_at",
                }
            )
        except Exception as exc:
            credential.status = ChannelCredential.Status.ERROR
            credential.last_verified_at = timezone.now()
            credential.last_error = str(exc)[:1000]
            credential.save(
                update_fields={
                    "status",
                    "last_verified_at",
                    "last_error",
                    "updated_at",
                }
            )
            return JsonResponse(
                {
                    "code": 1,
                    "msg": "渠道验证失败",
                    "data": serialize_credential(credential),
                },
                status=422,
            )
        return JsonResponse(
            {
                "code": 0,
                "msg": result.message,
                "data": serialize_credential(credential),
            }
        )


class CredentialTestSendView(
    LoginRequiredMixin,
    PermissionRequiredMixin,
    View,
):
    permission_required = "marketing.change_channelcredential"
    raise_exception = True

    def post(self, request, pk):
        credential = ChannelCredential.objects.filter(pk=pk).first()
        if credential is None:
            return JsonResponse({"code": 1, "msg": "渠道配置不存在。"}, status=404)
        try:
            data = _json_body(request)
            recipient = str(data.get("recipient") or "").strip()
            if not recipient:
                raise ValidationError({"recipient": "真实测试发送必须提供收件地址。"})
            request_data = SendRequest(
                recipient=recipient,
                idempotency_key=(
                    f"marketing-test-{credential.pk}-{uuid.uuid4().hex}"
                ),
                subject=str(data.get("subject") or "渠道连通性验证")[:255],
                text_body=str(data.get("text_body") or "这是一条渠道连通性验证消息。"),
            )
            adapter = channel_registry.build(
                credential.provider,
                credential=credential,
            )
            result = adapter.send(request_data)
        except ValidationError as exc:
            return JsonResponse(
                {
                    "code": 1,
                    "msg": "测试发送参数无效",
                    "errors": _validation_message(exc),
                },
                status=400,
            )
        except Exception as exc:
            credential.last_error = str(exc)[:1000]
            credential.save(update_fields=["last_error", "updated_at"])
            return JsonResponse(
                {
                    "code": 1,
                    "msg": "真实测试发送失败",
                    "data": serialize_credential(credential),
                },
                status=422,
            )

        credential.last_live_test_at = timezone.now()
        credential.last_error = ""
        credential.save(
            update_fields=[
                "last_live_test_at",
                "last_error",
                "updated_at",
            ]
        )
        return JsonResponse(
            {
                "code": 0,
                "msg": "真实测试发送已被服务商接受",
                "data": {
                    **serialize_credential(credential),
                    "provider_message_id": result.provider_message_id,
                    "status": credential.status,
                },
            }
        )


class CampaignListView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "marketing.view_marketingcampaign"
    raise_exception = True

    def get(self, request):
        campaigns = MarketingCampaign.objects.order_by("-updated_at")[:100]
        return JsonResponse(
            {
                "code": 0,
                "data": [serialize_campaign(item) for item in campaigns],
            }
        )

    def post(self, request):
        if not request.user.has_perm("marketing.add_marketingcampaign"):
            return JsonResponse({"code": 1, "msg": "无权创建活动。"}, status=403)
        try:
            data = _json_body(request)
        except ValidationError as exc:
            return JsonResponse(
                {"code": 1, "msg": "请求无效", "errors": _validation_message(exc)},
                status=400,
            )
        steps = data.pop("steps", None)
        if not isinstance(steps, list) or not steps:
            return JsonResponse(
                {"code": 1, "msg": "至少配置一个旅程步骤。"}, status=400
            )
        form = MarketingCampaignForm(data)
        step_defaults = {
            "delay_minutes": 0,
            "entry_conditions": {},
            "exit_conditions": {},
            "failure_policy": "retry",
            "max_attempts": 3,
            "is_active": True,
        }
        step_forms = [
            JourneyStepForm({**step_defaults, **item})
            for item in steps
            if isinstance(item, dict)
        ]
        if len(step_forms) != len(steps):
            return JsonResponse(
                {"code": 1, "msg": "旅程步骤必须是 JSON 对象。"},
                status=400,
            )
        if not form.is_valid() or not all(
            item.is_valid() for item in step_forms
        ):
            return JsonResponse(
                {
                    "code": 1,
                    "msg": "活动配置无效",
                    "errors": {
                        "campaign": _form_errors(form),
                        "steps": [_form_errors(item) for item in step_forms],
                    },
                },
                status=400,
            )
        with transaction.atomic():
            campaign = form.save(commit=False)
            campaign.owner = request.user
            campaign.created_by = request.user
            campaign.save()
            for step_form in step_forms:
                step = step_form.save(commit=False)
                step.campaign = campaign
                step.save()
        return JsonResponse(
            {"code": 0, "msg": "活动已创建", "data": serialize_campaign(campaign)},
            status=201,
        )


class CampaignActionView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "marketing.change_marketingcampaign"
    raise_exception = True

    def post(self, request, pk):
        campaign = MarketingCampaign.objects.filter(pk=pk).first()
        if campaign is None:
            return JsonResponse({"code": 1, "msg": "活动不存在。"}, status=404)
        try:
            action = _json_body(request).get("action")
            if action == "validate":
                self._validate_campaign(campaign, request.user)
            elif action == "approve":
                campaign.transition_to(
                    MarketingCampaign.Status.APPROVED, actor=request.user
                )
            elif action == "start":
                start_campaign(campaign)
            elif action == "pause":
                campaign.transition_to(
                    MarketingCampaign.Status.PAUSED, actor=request.user
                )
            elif action == "cancel":
                campaign.transition_to(
                    MarketingCampaign.Status.CANCELLED, actor=request.user
                )
            else:
                return JsonResponse({"code": 1, "msg": "未知活动操作。"}, status=400)
        except ValidationError as exc:
            return JsonResponse(
                {
                    "code": 1,
                    "msg": "活动操作失败",
                    "errors": _validation_message(exc),
                },
                status=409,
            )
        campaign.refresh_from_db()
        return JsonResponse(
            {"code": 0, "msg": "活动状态已更新", "data": serialize_campaign(campaign)}
        )

    @staticmethod
    @transaction.atomic
    def _validate_campaign(campaign, actor):
        if campaign.status != MarketingCampaign.Status.DRAFT:
            raise ValidationError({"status": "只有草稿活动可以发起验证。"})
        steps = list(campaign.journey_steps.filter(is_active=True))
        if not steps:
            raise ValidationError({"steps": "活动没有启用的旅程步骤。"})
        channels_required = {step.channel for step in steps}
        channels_ready = set(
            ChannelCredential.objects.filter(
                channel__in=channels_required,
                status=ChannelCredential.Status.LIVE_VERIFIED,
            ).values_list("channel", flat=True)
        )
        missing = sorted(channels_required - channels_ready)
        if missing:
            raise ValidationError(
                {"channels": f"渠道尚未真实验证：{', '.join(missing)}"}
            )
        campaign.transition_to(MarketingCampaign.Status.VALIDATING)
        snapshot = build_audience_snapshot(campaign, actor=actor)
        if snapshot.member_count < 1:
            raise ValidationError({"audience": "没有符合条件且已验证的公开联系人。"})
        campaign.transition_to(MarketingCampaign.Status.READY)


class LegacyMarketingExecuteView(LoginRequiredMixin, View):
    def post(self, request):
        return JsonResponse(
            {
                "code": 1,
                "msg": "旧机器人直接执行已停用，请创建、验证并审批营销活动。",
            },
            status=409,
        )


class LegacyMarketingDataView(DashboardDataView):
    pass


class LegacyMarketingConfigView(LoginRequiredMixin, View):
    def get(self, request):
        credentials = ChannelCredential.objects.order_by("channel", "name")
        return JsonResponse(
            {
                "code": 0,
                "msg": "渠道配置已迁移到加密凭证中心。",
                "data": [serialize_credential(item) for item in credentials],
            }
        )

    def post(self, request):
        return JsonResponse(
            {
                "code": 1,
                "msg": "旧配置格式已停用，请使用营销工作台渠道配置。",
            },
            status=409,
        )


class LegacyMarketingValidateView(DashboardDataView):
    pass


class LegacyMarketingLogView(LoginRequiredMixin, View):
    def get(self, request):
        attempts = DeliveryAttempt.objects.select_related(
            "outreach_task",
            "credential",
        ).order_by("-created_at")[:50]
        data = [
            {
                "id": item.pk,
                "campaign_id": item.outreach_task.campaign_id,
                "channel": (
                    item.credential.channel if item.credential else ""
                ),
                "status": item.status,
                "provider_message_id": item.provider_message_id,
                "error_code": item.error_code,
                "error_message": item.error_message,
                "created_at": item.created_at.isoformat(),
            }
            for item in attempts
        ]
        return JsonResponse({"code": 0, "msg": "", "data": data})
