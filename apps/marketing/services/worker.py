import hashlib
import json
import os
import random
import socket
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db.models import Max, Q
from django.template import Context, Template, TemplateSyntaxError
from django.utils import timezone

from apps.marketing.channels import (
    DeliveryStatus,
    SendRequest,
    channel_registry,
)
from apps.marketing.channels.base import (
    ChannelError,
    PermanentChannelError,
)
from apps.marketing.models import (
    ChannelCredential,
    DeliveryAttempt,
    MarketingCampaign,
    OutreachTask,
)
from apps.marketing.services.journey import campaign_metrics
from apps.marketing.services.policy import (
    enforce_campaign_guardrails,
    evaluate_send_policy,
)


DEFAULT_LEASE = timedelta(minutes=5)


def claim_next_task(worker_id, *, now=None, lease_duration=DEFAULT_LEASE):
    worker_id = str(worker_id or "").strip()
    if not worker_id:
        raise ValueError("worker_id is required")
    now = now or timezone.now()
    if lease_duration.total_seconds() <= 0:
        raise ValueError("lease_duration must be positive")
    claimable = (
        Q(status=OutreachTask.Status.SCHEDULED)
        & (Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
        & (Q(due_at__lte=now))
        & (Q(lease_owner="") | Q(lease_expires_at__isnull=True) | Q(lease_expires_at__lte=now))
    ) | (
        Q(status=OutreachTask.Status.SENDING)
        & (Q(lease_owner="") | Q(lease_expires_at__isnull=True) | Q(lease_expires_at__lte=now))
    )
    candidates = OutreachTask.objects.filter(
        claimable,
        campaign__status=MarketingCampaign.Status.RUNNING,
    ).order_by("due_at", "pk").values_list("pk", "status")[:20]
    for task_id, current_status in candidates:
        update_values = {
            "lease_owner": worker_id,
            "lease_expires_at": now + lease_duration,
            "updated_at": now,
        }
        if current_status == OutreachTask.Status.SCHEDULED:
            update_values["status"] = OutreachTask.Status.SENDING
        updated = OutreachTask.objects.filter(
            pk=task_id,
            status=current_status,
            campaign__status=MarketingCampaign.Status.RUNNING,
        ).filter(claimable).update(**update_values)
        if updated:
            return OutreachTask.objects.select_related(
                "campaign",
                "audience_member",
                "journey_step",
                "audience_member__customer",
                "audience_member__contact",
            ).get(pk=task_id)
    return None


class MarketingWorker:
    def __init__(
        self,
        *,
        worker_id=None,
        registry=None,
        clock=timezone.now,
        random_source=None,
        lease_duration=DEFAULT_LEASE,
    ):
        self.worker_id = worker_id or f"marketing-{socket.gethostname()}-{os.getpid()}"
        self.registry = registry or channel_registry
        self.clock = clock
        self.random_source = random_source or random.random
        self.lease_duration = lease_duration

    def run_once(self):
        now = self.clock()
        task = claim_next_task(
            self.worker_id,
            now=now,
            lease_duration=self.lease_duration,
        )
        if task is None:
            return False
        self._process(task, now=now)
        return True

    def run_until_idle(self, *, max_tasks=None):
        processed = 0
        while max_tasks is None or processed < max_tasks:
            if not self.run_once():
                break
            processed += 1
        return processed

    @staticmethod
    def _template(value, context):
        try:
            return Template(value or "").render(Context(context, autoescape=False))
        except (TemplateSyntaxError, TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "营销模板无效。",
                code="template_invalid",
            ) from exc

    def _request(self, task):
        member = task.audience_member
        context = {
            "customer_name": member.customer_name or member.customer.name,
            "contact_name": member.contact_name or getattr(member.contact, "contact_person", ""),
            "contact_position": member.contact_position or getattr(member.contact, "position", ""),
            "destination": member.destination,
        }
        return SendRequest(
            recipient=member.destination,
            idempotency_key=task.idempotency_key,
            subject=self._template(task.journey_step.template_subject, context),
            text_body=self._template(task.journey_step.template_body, context),
            metadata={
                "campaign_id": task.campaign_id,
                "audience_member_id": member.pk,
                "outreach_task_id": task.pk,
            },
        )

    @staticmethod
    def _request_digest(request):
        return hashlib.sha256(
            json.dumps(
                {
                    "idempotency_key": request.idempotency_key,
                    "text_body": request.text_body,
                    "subject": request.subject,
                },
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _request_summary(task, request):
        return {
            "channel": task.journey_step.channel,
            "destination_hash": task.audience_member.destination_hash,
            "subject_length": len(request.subject),
        }

    def _credential(self, task):
        channel = task.journey_step.channel
        policy = task.campaign.policy if isinstance(task.campaign.policy, dict) else {}
        configured = policy.get("channel_credentials", {})
        credential_id = configured.get(channel) if isinstance(configured, dict) else None
        queryset = ChannelCredential.objects.filter(
            channel=channel,
            status=ChannelCredential.Status.LIVE_VERIFIED,
        )
        if credential_id:
            queryset = queryset.filter(pk=credential_id)
        credential = queryset.order_by("pk").first()
        if credential is None:
            raise PermanentChannelError(
                "没有已真实验证的营销渠道凭证。",
                code="channel_not_ready",
            )
        return credential

    def _create_attempt(self, task, credential, request, now):
        attempt_number = (
            task.delivery_attempts.aggregate(max_number=Max("attempt_number"))["max_number"]
            or 0
        ) + 1
        return DeliveryAttempt.objects.create(
            outreach_task=task,
            credential=credential,
            attempt_number=attempt_number,
            status=DeliveryAttempt.Status.SENDING,
            request_digest=self._request_digest(request),
            request_summary=self._request_summary(task, request),
            started_at=now,
        )

    def _clear_lease(self, task, *, now, next_attempt_at=None):
        OutreachTask.objects.filter(
            pk=task.pk,
            lease_owner=self.worker_id,
        ).update(
            lease_owner="",
            lease_expires_at=None,
            next_attempt_at=next_attempt_at,
            updated_at=now,
        )

    def _schedule_retry(self, task, *, now, error):
        attempts = task.delivery_attempts.count()
        max_attempts = task.journey_step.max_attempts
        if not error.retryable or attempts >= max_attempts:
            task.transition_to(
                OutreachTask.Status.FAILED,
                outcome_source=OutreachTask.OutcomeSource.PROVIDER,
            )
            OutreachTask.objects.filter(pk=task.pk).update(
                last_error_code=error.code,
                last_error=str(error),
                lease_owner="",
                lease_expires_at=None,
                next_attempt_at=None,
                updated_at=now,
            )
            return
        policy = task.campaign.policy if isinstance(task.campaign.policy, dict) else {}
        try:
            base_seconds = int(policy.get("retry_base_seconds", 60))
        except (TypeError, ValueError):
            base_seconds = 60
        base_seconds = min(3600, max(1, base_seconds))
        delay = base_seconds * (2 ** max(0, attempts - 1))
        jitter = min(1, max(0, float(self.random_source())))
        delay += int(base_seconds * jitter)
        task.transition_to(OutreachTask.Status.SCHEDULED)
        OutreachTask.objects.filter(pk=task.pk).update(
            next_attempt_at=now + timedelta(seconds=delay),
            last_error_code=error.code,
            last_error=str(error),
            lease_owner="",
            lease_expires_at=None,
            updated_at=now,
        )

    def _reconcile_accepted(self, task, *, now):
        attempt = task.delivery_attempts.filter(
            status=DeliveryAttempt.Status.ACCEPTED,
        ).exclude(provider_message_id__isnull=True).exclude(
            provider_message_id="",
        ).order_by("-attempt_number").first()
        if attempt is None:
            return False
        try:
            task.transition_to(
                OutreachTask.Status.ACCEPTED,
                provider_message_id=attempt.provider_message_id,
            )
        except ValidationError:
            self._clear_lease(task, now=now)
        else:
            self._clear_lease(task, now=now)
        return True

    @staticmethod
    def _close_stale_attempts(task, *, now):
        return task.delivery_attempts.filter(
            status=DeliveryAttempt.Status.SENDING,
        ).update(
            status=DeliveryAttempt.Status.FAILED,
            error_code="lease_expired",
            error_category="retryable",
            error_message="Worker 租约过期，未取得服务商确认结果。",
            finished_at=now,
            updated_at=now,
        )

    def _process(self, task, *, now):
        if self._reconcile_accepted(task, now=now):
            return
        self._close_stale_attempts(task, now=now)
        guardrail = enforce_campaign_guardrails(task.campaign)
        if guardrail is not None:
            task.transition_to(OutreachTask.Status.CANCELLED)
            self._clear_lease(task, now=now)
            return
        policy = evaluate_send_policy(task, at=now)
        if not policy.allowed:
            if policy.code == "suppressed":
                task.transition_to(OutreachTask.Status.SUPPRESSED)
                self._clear_lease(task, now=now)
            elif policy.retry_at is not None:
                task.transition_to(OutreachTask.Status.SCHEDULED)
                self._clear_lease(task, now=now, next_attempt_at=policy.retry_at)
            else:
                task.transition_to(OutreachTask.Status.CANCELLED)
                self._clear_lease(task, now=now)
            return

        attempt = None
        provider_confirmed = False
        try:
            credential = self._credential(task)
            request = self._request(task)
            attempt = self._create_attempt(task, credential, request, now)
            adapter = self.registry.build(
                credential.provider,
                credential=credential,
            )
            result = adapter.send(request)
            task_status = result.status
            if task_status in {
                DeliveryStatus.DELIVERED,
                DeliveryStatus.REPLIED,
            }:
                task_status = DeliveryStatus.ACCEPTED
            attempt_status = (
                DeliveryAttempt.Status.BOUNCED
                if result.status == DeliveryStatus.BOUNCED
                else DeliveryAttempt.Status.ACCEPTED
            )
            attempt.status = attempt_status
            attempt.provider_message_id = result.provider_message_id
            attempt.response_summary = dict(result.safe_response)
            attempt.finished_at = now
            attempt.save(update_fields=[
                "status",
                "provider_message_id",
                "response_summary",
                "finished_at",
                "updated_at",
            ])
            provider_confirmed = True
            try:
                task.transition_to(
                    task_status.value,
                    provider_message_id=result.provider_message_id,
                )
            except ValidationError:
                self._clear_lease(task, now=now)
                return
            self._clear_lease(task, now=now)
        except (ChannelError, ValidationError, ValueError) as error:
            if provider_confirmed:
                self._clear_lease(task, now=now)
                return
            channel_error = error if isinstance(error, ChannelError) else PermanentChannelError(
                "营销任务处理失败。",
                code="marketing_task_invalid",
            )
            if attempt is not None:
                attempt.status = DeliveryAttempt.Status.FAILED
                attempt.error_code = channel_error.code
                attempt.error_category = "retryable" if channel_error.retryable else "permanent"
                attempt.error_message = str(channel_error)
                attempt.finished_at = now
                attempt.save(update_fields=[
                    "status",
                    "error_code",
                    "error_category",
                    "error_message",
                    "finished_at",
                    "updated_at",
                ])
            self._schedule_retry(task, now=now, error=channel_error)


__all__ = ["MarketingWorker", "claim_next_task", "campaign_metrics"]
