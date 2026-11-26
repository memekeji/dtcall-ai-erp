import hashlib
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        abstract = True


class MarketingCampaign(TimestampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        VALIDATING = "validating", "验证中"
        READY = "ready", "待审批"
        APPROVED = "approved", "已审批"
        RUNNING = "running", "运行中"
        PAUSED = "paused", "已暂停"
        COMPLETED = "completed", "已完成"
        FAILED = "failed", "失败"
        CANCELLED = "cancelled", "已取消"

    TRANSITIONS = {
        Status.DRAFT: {Status.VALIDATING, Status.CANCELLED},
        Status.VALIDATING: {
            Status.DRAFT,
            Status.READY,
            Status.FAILED,
            Status.CANCELLED,
        },
        Status.READY: {Status.DRAFT, Status.APPROVED, Status.CANCELLED},
        Status.APPROVED: {Status.RUNNING, Status.CANCELLED},
        Status.RUNNING: {
            Status.PAUSED,
            Status.COMPLETED,
            Status.FAILED,
            Status.CANCELLED,
        },
        Status.PAUSED: {
            Status.RUNNING,
            Status.COMPLETED,
            Status.FAILED,
            Status.CANCELLED,
        },
        Status.COMPLETED: set(),
        Status.FAILED: set(),
        Status.CANCELLED: set(),
    }

    name = models.CharField(max_length=200, verbose_name="活动名称")
    objective = models.TextField(verbose_name="营销目标")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name="状态",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_marketing_campaigns",
        verbose_name="负责人",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_marketing_campaigns",
        verbose_name="创建人",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_marketing_campaigns",
        verbose_name="审批人",
    )
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name="审批时间")
    target_definition = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="目标定义",
    )
    budget_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="预算金额",
    )
    daily_frequency_limit = models.PositiveSmallIntegerField(
        default=1,
        verbose_name="单联系人每日触达上限",
    )
    total_frequency_limit = models.PositiveSmallIntegerField(
        default=5,
        verbose_name="单联系人总触达上限",
    )
    quiet_hours_start = models.TimeField(
        null=True,
        blank=True,
        verbose_name="静默时段开始",
    )
    quiet_hours_end = models.TimeField(
        null=True,
        blank=True,
        verbose_name="静默时段结束",
    )
    timezone_name = models.CharField(
        max_length=64,
        default="Asia/Shanghai",
        verbose_name="活动时区",
    )
    policy = models.JSONField(default=dict, blank=True, verbose_name="合规策略")

    class Meta:
        verbose_name = "营销活动"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(
                fields=["status", "updated_at"],
                name="mkt_campaign_status_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    ~Q(
                        status__in=[
                            "approved",
                            "running",
                            "paused",
                            "completed",
                        ]
                    )
                    | (
                        Q(approved_by__isnull=False)
                        & Q(approved_at__isnull=False)
                    )
                ),
                name="mkt_campaign_approval_ck",
            ),
        ]

    def transition_to(self, new_status, *, actor=None):
        new_status = str(new_status)
        if new_status not in self.Status.values:
            raise ValidationError({"status": f"未知的活动状态：{new_status}"})
        current_status = str(self.status)
        if new_status not in self.TRANSITIONS.get(current_status, set()):
            raise ValidationError(
                {"status": f"不允许从 {current_status} 转换为 {new_status}"}
            )
        if new_status == self.Status.APPROVED and actor is None:
            raise ValidationError({"approved_by": "活动审批必须记录审批人。"})

        update_values = {"status": new_status, "updated_at": timezone.now()}
        if new_status == self.Status.APPROVED:
            update_values.update(
                approved_by=actor,
                approved_at=timezone.now(),
            )
        updated = type(self).objects.filter(
            pk=self.pk,
            status=current_status,
        ).update(**update_values)
        if not updated:
            raise ValidationError({"status": "活动状态已发生变化，请刷新后重试。"})

        self.status = new_status
        self.updated_at = update_values["updated_at"]
        if new_status == self.Status.APPROVED:
            self.approved_by = actor
            self.approved_at = update_values["approved_at"]

    def __str__(self):
        return self.name


class AudienceSnapshot(TimestampedModel):
    class Status(models.TextChoices):
        BUILDING = "building", "构建中"
        FROZEN = "frozen", "已冻结"

    campaign = models.ForeignKey(
        MarketingCampaign,
        on_delete=models.CASCADE,
        related_name="audience_snapshots",
        verbose_name="营销活动",
    )
    version = models.PositiveIntegerField(default=1, verbose_name="快照版本")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.BUILDING,
        verbose_name="状态",
    )
    selection_criteria = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="受众筛选条件",
    )
    member_count = models.PositiveIntegerField(default=0, verbose_name="成员数量")
    frozen_at = models.DateTimeField(null=True, blank=True, verbose_name="冻结时间")
    frozen_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="frozen_marketing_audiences",
        verbose_name="冻结人",
    )

    class Meta:
        verbose_name = "营销受众快照"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "version"],
                name="mkt_snapshot_version_uniq",
            ),
        ]

    def freeze(self, *, actor):
        if actor is None:
            raise ValidationError({"frozen_by": "冻结受众必须记录操作人。"})
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            if locked.status != self.Status.BUILDING:
                raise ValidationError({"status": "受众快照已冻结。"})

            frozen_at = timezone.now()
            member_count = locked.members.count()
            type(self).objects.filter(pk=self.pk).update(
                status=self.Status.FROZEN,
                member_count=member_count,
                frozen_at=frozen_at,
                frozen_by=actor,
                updated_at=frozen_at,
            )

        self.status = self.Status.FROZEN
        self.member_count = member_count
        self.frozen_at = frozen_at
        self.frozen_by = actor
        self.updated_at = frozen_at


class MarketingJourneyStep(TimestampedModel):
    class Channel(models.TextChoices):
        EMAIL = "email", "邮件"
        SMS = "sms", "短信"
        SIP = "sip", "SIP 外呼"
        WECOM = "wecom", "企业微信"

    class FailurePolicy(models.TextChoices):
        RETRY = "retry", "重试"
        CONTINUE = "continue", "继续下一步"
        STOP_MEMBER = "stop_member", "停止该联系人旅程"
        PAUSE_CAMPAIGN = "pause_campaign", "暂停活动"

    campaign = models.ForeignKey(
        MarketingCampaign,
        on_delete=models.CASCADE,
        related_name="journey_steps",
        verbose_name="营销活动",
    )
    key = models.SlugField(max_length=80, verbose_name="步骤标识")
    position = models.PositiveSmallIntegerField(verbose_name="步骤顺序")
    channel = models.CharField(
        max_length=20,
        choices=Channel.choices,
        verbose_name="渠道",
    )
    delay_minutes = models.PositiveIntegerField(default=0, verbose_name="延迟分钟")
    template_subject = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="模板主题",
    )
    template_body = models.TextField(verbose_name="内容模板")
    entry_conditions = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="进入条件",
    )
    exit_conditions = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="退出条件",
    )
    failure_policy = models.CharField(
        max_length=20,
        choices=FailurePolicy.choices,
        default=FailurePolicy.RETRY,
        verbose_name="失败策略",
    )
    max_attempts = models.PositiveSmallIntegerField(default=3, verbose_name="最大尝试次数")
    is_active = models.BooleanField(default=True, verbose_name="是否启用")

    class Meta:
        verbose_name = "营销旅程步骤"
        verbose_name_plural = verbose_name
        ordering = ["campaign_id", "position", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "key"],
                name="mkt_step_key_uniq",
            ),
            models.UniqueConstraint(
                fields=["campaign", "position"],
                name="mkt_step_position_uniq",
            ),
        ]


def _normalize_destination(channel, destination):
    rendered = str(destination or "").strip()
    if channel == MarketingJourneyStep.Channel.EMAIL:
        return rendered.lower()
    if channel in {
        MarketingJourneyStep.Channel.SMS,
        MarketingJourneyStep.Channel.SIP,
    }:
        prefix = "+" if rendered.startswith("+") else ""
        return prefix + re.sub(r"\D", "", rendered)
    return rendered


def _sha256(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AudienceMemberQuerySet(models.QuerySet):
    FROZEN_MESSAGE = "受众快照已冻结，成员不可变更。"
    IDENTITY_FIELDS = {
        "snapshot",
        "snapshot_id",
        "customer",
        "customer_id",
        "contact",
        "contact_id",
        "channel",
        "destination",
        "destination_hash",
        "customer_name",
        "contact_name",
        "contact_position",
    }

    def _assert_mutable(self):
        if self.filter(snapshot__status=AudienceSnapshot.Status.FROZEN).exists():
            raise ValidationError({"snapshot": self.FROZEN_MESSAGE})

    @staticmethod
    def _lock_snapshots(objects):
        snapshot_ids = {obj.snapshot_id for obj in objects if obj.snapshot_id}
        snapshots = {
            snapshot.pk: snapshot
            for snapshot in AudienceSnapshot.objects.select_for_update().filter(
                pk__in=snapshot_ids
            )
        }
        if any(
            snapshot.status == AudienceSnapshot.Status.FROZEN
            for snapshot in snapshots.values()
        ):
            raise ValidationError(
                {"snapshot": AudienceMemberQuerySet.FROZEN_MESSAGE}
            )

    def update(self, **kwargs):
        self._assert_mutable()
        protected_fields = self.IDENTITY_FIELDS.intersection(kwargs)
        is_prepared_bulk_update = protected_fields and all(
            isinstance(kwargs[field], models.Case) for field in protected_fields
        )
        if protected_fields and not is_prepared_bulk_update:
            raise ValidationError(
                {
                    "destination": (
                        "受众身份字段不可直接 update；请修改实例后保存，"
                        "或使用 bulk_update 同步规范化字段。"
                    )
                }
            )
        return super().update(**kwargs)

    def delete(self):
        self._assert_mutable()
        return super().delete()

    def bulk_create(self, objs, **kwargs):
        objects = list(objs)
        with transaction.atomic():
            self._lock_snapshots(objects)
            for member in objects:
                member._prepare_for_persistence()
            return super().bulk_create(objects, **kwargs)

    def bulk_update(self, objs, fields, **kwargs):
        objects = list(objs)
        field_names = list(fields)
        if {"snapshot", "snapshot_id"}.intersection(field_names):
            raise ValidationError({"snapshot": "受众成员不可迁移到其他快照。"})
        if {
            "customer",
            "customer_id",
            "contact",
            "contact_id",
            "channel",
            "destination",
        }.intersection(field_names):
            for derived_field in (
                "destination_hash",
                "customer_name",
                "contact_name",
                "contact_position",
            ):
                if derived_field not in field_names:
                    field_names.append(derived_field)
        with transaction.atomic():
            self._lock_snapshots(objects)
            for member in objects:
                member._prepare_for_persistence()
            return super().bulk_update(objects, field_names, **kwargs)


class AudienceMember(TimestampedModel):
    snapshot = models.ForeignKey(
        AudienceSnapshot,
        on_delete=models.CASCADE,
        related_name="members",
        verbose_name="受众快照",
    )
    customer = models.ForeignKey(
        "customer.Customer",
        on_delete=models.CASCADE,
        related_name="marketing_audience_memberships",
        verbose_name="客户",
    )
    contact = models.ForeignKey(
        "customer.Contact",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="marketing_audience_memberships",
        verbose_name="联系人",
    )
    channel = models.CharField(
        max_length=20,
        choices=MarketingJourneyStep.Channel.choices,
        verbose_name="首选渠道",
    )
    destination = models.CharField(max_length=320, verbose_name="冻结触达地址")
    destination_hash = models.CharField(
        max_length=64,
        editable=False,
        verbose_name="触达地址哈希",
    )
    customer_name = models.CharField(max_length=255, blank=True, verbose_name="冻结客户名")
    contact_name = models.CharField(max_length=100, blank=True, verbose_name="冻结联系人名")
    contact_position = models.CharField(max_length=100, blank=True, verbose_name="冻结联系人职位")
    qualification_evidence = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="准入依据",
    )
    objects = AudienceMemberQuerySet.as_manager()

    class Meta:
        verbose_name = "营销受众成员"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "snapshot",
                    "channel",
                    "destination_hash",
                ],
                name="mkt_member_identity_uniq",
            ),
        ]

    def _prepare_for_persistence(self):
        normalized = _normalize_destination(self.channel, self.destination)
        if not normalized:
            raise ValidationError({"destination": "触达地址不能为空。"})
        self.destination = normalized
        self.destination_hash = _sha256(normalized)
        if not self.customer_name:
            self.customer_name = self.customer.name
        if self.contact:
            if not self.contact_name:
                self.contact_name = self.contact.contact_person or ""
            if not self.contact_position:
                self.contact_position = self.contact.position or ""

    def save(self, *args, **kwargs):
        with transaction.atomic():
            snapshot = AudienceSnapshot.objects.select_for_update().get(
                pk=self.snapshot_id
            )
            if snapshot.status == AudienceSnapshot.Status.FROZEN:
                raise ValidationError(
                    {"snapshot": AudienceMemberQuerySet.FROZEN_MESSAGE}
                )
            self._prepare_for_persistence()
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            snapshot = AudienceSnapshot.objects.select_for_update().get(
                pk=self.snapshot_id
            )
            if snapshot.status == AudienceSnapshot.Status.FROZEN:
                raise ValidationError(
                    {"snapshot": AudienceMemberQuerySet.FROZEN_MESSAGE}
                )
            return super().delete(*args, **kwargs)


class OutreachTask(TimestampedModel):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "待执行"
        SENDING = "sending", "发送中"
        ACCEPTED = "accepted", "服务商已接受"
        DELIVERED = "delivered", "已送达"
        REPLIED = "replied", "已回复"
        BOUNCED = "bounced", "退信"
        FAILED = "failed", "失败"
        SUPPRESSED = "suppressed", "已抑制"
        CANCELLED = "cancelled", "已取消"

    class OutcomeSource(models.TextChoices):
        PROVIDER = "provider", "服务商"
        WEBHOOK = "webhook", "服务商回调"
        MANUAL = "manual", "人工录入"
        IMPORTED = "imported", "外部导入"

    TRANSITIONS = {
        Status.SCHEDULED: {
            Status.SENDING,
            Status.SUPPRESSED,
            Status.CANCELLED,
        },
        Status.SENDING: {
            Status.ACCEPTED,
            Status.SCHEDULED,
            Status.FAILED,
            Status.BOUNCED,
            Status.CANCELLED,
        },
        Status.ACCEPTED: {
            Status.DELIVERED,
            Status.REPLIED,
            Status.BOUNCED,
            Status.FAILED,
            Status.CANCELLED,
        },
        Status.DELIVERED: {
            Status.REPLIED,
            Status.BOUNCED,
            Status.CANCELLED,
        },
        Status.REPLIED: set(),
        Status.BOUNCED: set(),
        Status.FAILED: set(),
        Status.SUPPRESSED: set(),
        Status.CANCELLED: set(),
    }
    PROVIDER_CONFIRMED_STATUSES = {
        Status.ACCEPTED,
        Status.DELIVERED,
        Status.REPLIED,
        Status.BOUNCED,
    }

    campaign = models.ForeignKey(
        MarketingCampaign,
        on_delete=models.CASCADE,
        related_name="outreach_tasks",
        verbose_name="营销活动",
    )
    audience_member = models.ForeignKey(
        AudienceMember,
        on_delete=models.CASCADE,
        related_name="outreach_tasks",
        verbose_name="受众成员",
    )
    journey_step = models.ForeignKey(
        MarketingJourneyStep,
        on_delete=models.CASCADE,
        related_name="outreach_tasks",
        verbose_name="旅程步骤",
    )
    idempotency_key = models.CharField(
        max_length=255,
        unique=True,
        verbose_name="幂等键",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED,
        verbose_name="状态",
    )
    due_at = models.DateTimeField(default=timezone.now, verbose_name="计划执行时间")
    provider_message_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name="服务商消息 ID",
    )
    outcome_source = models.CharField(
        max_length=20,
        choices=OutcomeSource.choices,
        default=OutcomeSource.PROVIDER,
        verbose_name="结果来源",
    )
    audited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audited_outreach_outcomes",
        verbose_name="结果审计人",
    )
    audit_reference = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="结果审计依据",
    )
    lease_owner = models.CharField(max_length=200, blank=True, verbose_name="租约持有者")
    lease_expires_at = models.DateTimeField(null=True, blank=True, verbose_name="租约过期时间")
    next_attempt_at = models.DateTimeField(null=True, blank=True, verbose_name="下次尝试时间")
    last_error_code = models.CharField(max_length=100, blank=True, verbose_name="最近错误码")
    last_error = models.TextField(blank=True, verbose_name="最近错误摘要")

    class Meta:
        verbose_name = "营销触达任务"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(
                fields=["status", "due_at"],
                name="mkt_task_status_due_idx",
            ),
            models.Index(
                fields=["status", "lease_expires_at"],
                name="mkt_task_status_lease_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    ~Q(
                        status__in=[
                            "accepted",
                            "delivered",
                            "replied",
                            "bounced",
                        ]
                    )
                    | (
                        Q(provider_message_id__isnull=False)
                        & ~Q(provider_message_id="")
                    )
                ),
                name="mkt_task_provider_id_ck",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(outcome_source__in=["manual", "imported"])
                    | (
                        Q(audited_by__isnull=False)
                        & ~Q(audit_reference="")
                    )
                ),
                name="mkt_task_manual_audit_ck",
            ),
        ]

    def clean(self):
        errors = {}
        if self.audience_member_id and self.journey_step_id and self.campaign_id:
            member_campaign_id = self.audience_member.snapshot.campaign_id
            if member_campaign_id != self.campaign_id:
                errors["audience_member"] = "受众成员不属于当前活动。"
            if self.journey_step.campaign_id != self.campaign_id:
                errors["journey_step"] = "旅程步骤不属于当前活动。"
            if self.audience_member.snapshot.status != AudienceSnapshot.Status.FROZEN:
                errors["audience_member"] = "只能为已冻结受众创建触达任务。"
        self._validate_outcome(errors)
        if errors:
            raise ValidationError(errors)

    def _validate_outcome(self, errors):
        if self.status in self.PROVIDER_CONFIRMED_STATUSES:
            if not str(self.provider_message_id or "").strip():
                errors["provider_message_id"] = (
                    "服务商确认状态必须包含服务商消息 ID。"
                )
        if self.outcome_source in {
            self.OutcomeSource.MANUAL,
            self.OutcomeSource.IMPORTED,
        }:
            if self.audited_by_id is None or not self.audit_reference.strip():
                errors["outcome_source"] = (
                    "人工或导入结果必须记录审计人和审计依据。"
                )

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def transition_to(
        self,
        new_status,
        *,
        provider_message_id=None,
        outcome_source=None,
        audited_by=None,
        audit_reference="",
    ):
        new_status = str(new_status)
        current_status = str(self.status)
        candidate_message_id = (
            self.provider_message_id
            if provider_message_id is None
            else str(provider_message_id).strip()
        )
        candidate_source = outcome_source or self.outcome_source

        validation_errors = {}
        if new_status in self.PROVIDER_CONFIRMED_STATUSES and not candidate_message_id:
            validation_errors["provider_message_id"] = (
                "服务商确认状态必须包含服务商消息 ID。"
            )
        if candidate_source in {
            self.OutcomeSource.MANUAL,
            self.OutcomeSource.IMPORTED,
        } and new_status in self.PROVIDER_CONFIRMED_STATUSES:
            if audited_by is None or not str(audit_reference).strip():
                validation_errors["outcome_source"] = (
                    "人工或导入结果必须记录审计人和审计依据。"
                )
        if validation_errors:
            raise ValidationError(validation_errors)
        if new_status not in self.Status.values:
            raise ValidationError({"status": f"未知的触达状态：{new_status}"})
        if new_status not in self.TRANSITIONS.get(current_status, set()):
            raise ValidationError(
                {"status": f"不允许从 {current_status} 转换为 {new_status}"}
            )

        changed_at = timezone.now()
        update_values = {
            "status": new_status,
            "provider_message_id": candidate_message_id,
            "outcome_source": candidate_source,
            "updated_at": changed_at,
        }
        if candidate_source in {
            self.OutcomeSource.MANUAL,
            self.OutcomeSource.IMPORTED,
        }:
            update_values.update(
                audited_by=audited_by,
                audit_reference=str(audit_reference).strip(),
            )
        updated = type(self).objects.filter(
            pk=self.pk,
            status=current_status,
        ).update(**update_values)
        if not updated:
            raise ValidationError({"status": "触达状态已发生变化，请刷新后重试。"})

        self.status = new_status
        self.provider_message_id = candidate_message_id
        self.outcome_source = candidate_source
        self.updated_at = changed_at
        if "audited_by" in update_values:
            self.audited_by = audited_by
            self.audit_reference = update_values["audit_reference"]


class ChannelCredential(TimestampedModel):
    class Status(models.TextChoices):
        UNCONFIGURED = "unconfigured", "未配置"
        CONFIGURATION_VALID = "configuration_valid", "配置有效"
        LIVE_VERIFIED = "live_verified", "真实渠道已验证"
        DISABLED = "disabled", "已禁用"
        ERROR = "error", "异常"

    name = models.CharField(max_length=120, verbose_name="渠道配置名称")
    channel = models.CharField(
        max_length=20,
        choices=MarketingJourneyStep.Channel.choices,
        verbose_name="渠道",
    )
    provider = models.CharField(max_length=80, verbose_name="服务商标识")
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.UNCONFIGURED,
        verbose_name="验证状态",
    )
    encrypted_payload = models.TextField(blank=True, verbose_name="加密凭证")
    key_version = models.PositiveIntegerField(default=1, verbose_name="密钥版本")
    masked_summary = models.JSONField(default=dict, blank=True, verbose_name="掩码摘要")
    capabilities = models.JSONField(default=list, blank=True, verbose_name="渠道能力")
    last_verified_at = models.DateTimeField(null=True, blank=True, verbose_name="最近验证时间")
    last_live_test_at = models.DateTimeField(null=True, blank=True, verbose_name="最近真实试发时间")
    last_error = models.TextField(blank=True, verbose_name="最近验证错误")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_channel_credentials",
        verbose_name="创建人",
    )

    class Meta:
        verbose_name = "营销渠道凭证"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=["channel", "provider", "name"],
                name="mkt_credential_name_uniq",
            ),
        ]

    def __str__(self):
        return self.name


class DeliveryAttempt(TimestampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "待调用"
        SENDING = "sending", "调用中"
        ACCEPTED = "accepted", "服务商已接受"
        DELIVERED = "delivered", "已送达"
        BOUNCED = "bounced", "退信"
        FAILED = "failed", "失败"

    class OutcomeSource(models.TextChoices):
        PROVIDER = "provider", "服务商响应"
        WEBHOOK = "webhook", "服务商回调"
        MANUAL = "manual", "人工录入"
        IMPORTED = "imported", "外部导入"

    PROVIDER_CONFIRMED_STATUSES = {
        Status.ACCEPTED,
        Status.DELIVERED,
        Status.BOUNCED,
    }

    outreach_task = models.ForeignKey(
        OutreachTask,
        on_delete=models.CASCADE,
        related_name="delivery_attempts",
        verbose_name="触达任务",
    )
    credential = models.ForeignKey(
        ChannelCredential,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="delivery_attempts",
        verbose_name="渠道凭证",
    )
    attempt_number = models.PositiveSmallIntegerField(verbose_name="尝试序号")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="状态",
    )
    provider_message_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name="服务商消息 ID",
    )
    outcome_source = models.CharField(
        max_length=20,
        choices=OutcomeSource.choices,
        default=OutcomeSource.PROVIDER,
        verbose_name="结果来源",
    )
    audited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audited_delivery_attempts",
        verbose_name="结果审计人",
    )
    audit_reference = models.CharField(max_length=255, blank=True, verbose_name="审计依据")
    request_digest = models.CharField(max_length=64, blank=True, verbose_name="请求摘要")
    request_summary = models.JSONField(default=dict, blank=True, verbose_name="脱敏请求摘要")
    response_summary = models.JSONField(default=dict, blank=True, verbose_name="脱敏响应摘要")
    error_code = models.CharField(max_length=100, blank=True, verbose_name="错误码")
    error_category = models.CharField(max_length=50, blank=True, verbose_name="错误分类")
    error_message = models.TextField(blank=True, verbose_name="脱敏错误摘要")
    started_at = models.DateTimeField(null=True, blank=True, verbose_name="开始时间")
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name="结束时间")

    class Meta:
        verbose_name = "渠道投递尝试"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=["outreach_task", "attempt_number"],
                name="mkt_attempt_number_uniq",
            ),
            models.UniqueConstraint(
                fields=["credential", "provider_message_id"],
                name="mkt_provider_message_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status__in=["accepted", "delivered", "bounced"])
                    | (
                        Q(provider_message_id__isnull=False)
                        & ~Q(provider_message_id="")
                    )
                ),
                name="mkt_attempt_provider_id_ck",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(outcome_source__in=["manual", "imported"])
                    | (
                        Q(audited_by__isnull=False)
                        & ~Q(audit_reference="")
                    )
                ),
                name="mkt_attempt_manual_audit_ck",
            ),
        ]

    def clean(self):
        errors = {}
        if (
            self.status in self.PROVIDER_CONFIRMED_STATUSES
            and not str(self.provider_message_id or "").strip()
        ):
            errors["provider_message_id"] = (
                "服务商确认状态必须包含服务商消息 ID。"
            )
        if self.outcome_source in {
            self.OutcomeSource.MANUAL,
            self.OutcomeSource.IMPORTED,
        }:
            if self.audited_by_id is None or not str(self.audit_reference or "").strip():
                errors["outcome_source"] = (
                    "人工或导入结果必须记录审计人和审计依据。"
                )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


class ChannelWebhookEvent(TimestampedModel):
    class EventType(models.TextChoices):
        ACCEPTED = "accepted", "服务商已接受"
        DELIVERED = "delivered", "已送达"
        FAILED = "failed", "失败"
        BOUNCED = "bounced", "退信"
        CALL_STATUS = "call_status", "通话状态"
        REPLIED = "replied", "回复"
        UNSUBSCRIBED = "unsubscribed", "退订"
        COMPLAINED = "complained", "投诉"

    class Status(models.TextChoices):
        RECEIVED = "received", "已接收"
        PROCESSED = "processed", "已处理"
        REJECTED = "rejected", "已拒绝"
        FAILED = "failed", "处理失败"

    credential = models.ForeignKey(
        ChannelCredential,
        on_delete=models.CASCADE,
        related_name="webhook_events",
        verbose_name="渠道凭证",
    )
    provider_event_id = models.CharField(max_length=255, verbose_name="服务商事件 ID")
    provider_message_id = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="服务商消息 ID",
    )
    event_type = models.CharField(
        max_length=30,
        choices=EventType.choices,
        verbose_name="事件类型",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RECEIVED,
        verbose_name="处理状态",
    )
    signature_verified = models.BooleanField(default=False, verbose_name="签名已验证")
    payload = models.JSONField(default=dict, blank=True, verbose_name="回调原文")
    error = models.TextField(blank=True, verbose_name="处理错误摘要")
    processed_at = models.DateTimeField(null=True, blank=True, verbose_name="处理时间")

    class Meta:
        verbose_name = "渠道回调事件"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=["credential", "provider_event_id"],
                name="mkt_webhook_event_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="mkt_webhook_status_idx",
            ),
            models.Index(
                fields=["provider_message_id"],
                name="mkt_webhook_message_idx",
            ),
        ]


class SuppressionEntry(TimestampedModel):
    class Scope(models.TextChoices):
        GLOBAL = "global", "全局"
        CHANNEL = "channel", "渠道"
        CAMPAIGN = "campaign", "活动"

    class IdentifierType(models.TextChoices):
        EMAIL = "email", "邮箱"
        PHONE = "phone", "电话"
        WECOM = "wecom", "企业微信标识"
        DOMAIN = "domain", "域名"

    class Reason(models.TextChoices):
        COMPLAINT = "complaint", "投诉"
        UNSUBSCRIBE = "unsubscribe", "退订"
        DO_NOT_CONTACT = "do_not_contact", "勿扰"
        INVALID = "invalid", "无效地址"
        POSITIVE_REPLY = "positive_reply", "积极回复后停止自动触达"
        MANUAL = "manual", "人工禁止联系"

    SCOPE_PRIORITIES = {
        Scope.GLOBAL: 300,
        Scope.CHANNEL: 200,
        Scope.CAMPAIGN: 100,
    }
    REASON_PRIORITIES = {
        Reason.COMPLAINT: 60,
        Reason.UNSUBSCRIBE: 50,
        Reason.DO_NOT_CONTACT: 40,
        Reason.INVALID: 30,
        Reason.POSITIVE_REPLY: 20,
        Reason.MANUAL: 10,
    }

    identifier_type = models.CharField(
        max_length=20,
        choices=IdentifierType.choices,
        verbose_name="标识类型",
    )
    identifier_hash = models.CharField(max_length=64, editable=False, verbose_name="标识哈希")
    masked_identifier = models.CharField(max_length=120, blank=True, verbose_name="掩码标识")
    scope = models.CharField(
        max_length=20,
        choices=Scope.choices,
        default=Scope.GLOBAL,
        verbose_name="抑制范围",
    )
    scope_key = models.CharField(max_length=80, editable=False, verbose_name="范围键")
    scope_priority = models.PositiveSmallIntegerField(editable=False, verbose_name="范围优先级")
    reason_priority = models.PositiveSmallIntegerField(editable=False, verbose_name="原因优先级")
    channel = models.CharField(
        max_length=20,
        choices=MarketingJourneyStep.Channel.choices,
        blank=True,
        verbose_name="渠道",
    )
    campaign = models.ForeignKey(
        MarketingCampaign,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="suppression_entries",
        verbose_name="活动",
    )
    reason = models.CharField(max_length=30, choices=Reason.choices, verbose_name="抑制原因")
    is_active = models.BooleanField(default=True, verbose_name="是否有效")
    expires_at = models.DateTimeField(null=True, blank=True, verbose_name="过期时间")
    source_reference = models.CharField(max_length=255, blank=True, verbose_name="来源依据")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_suppression_entries",
        verbose_name="创建人",
    )

    class Meta:
        verbose_name = "营销抑制名单"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=["identifier_type", "identifier_hash", "scope_key"],
                name="mkt_suppression_scope_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["identifier_type", "identifier_hash", "is_active"],
                name="mkt_suppression_match_idx",
            ),
        ]

    @classmethod
    def normalize_identifier(cls, identifier, identifier_type):
        rendered = str(identifier or "").strip()
        if identifier_type in {cls.IdentifierType.EMAIL, cls.IdentifierType.DOMAIN}:
            return rendered.lower()
        if identifier_type == cls.IdentifierType.PHONE:
            prefix = "+" if rendered.startswith("+") else ""
            return prefix + re.sub(r"\D", "", rendered)
        return rendered

    @classmethod
    def _mask_identifier(cls, normalized, identifier_type):
        if identifier_type == cls.IdentifierType.EMAIL and "@" in normalized:
            local, domain = normalized.split("@", 1)
            return f"{local[:2]}***@{domain}"
        if identifier_type == cls.IdentifierType.PHONE and len(normalized) >= 7:
            return f"{normalized[:3]}****{normalized[-4:]}"
        return f"{normalized[:2]}***" if normalized else ""

    def clean(self):
        errors = {}
        if self.scope == self.Scope.CHANNEL and not self.channel:
            errors["channel"] = "渠道级抑制必须指定渠道。"
        if self.scope == self.Scope.CAMPAIGN and self.campaign_id is None:
            errors["campaign"] = "活动级抑制必须指定活动。"
        if self.scope == self.Scope.GLOBAL and (self.channel or self.campaign_id):
            errors["scope"] = "全局抑制不能绑定渠道或活动。"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.scope == self.Scope.GLOBAL:
            self.scope_key = self.Scope.GLOBAL
        elif self.scope == self.Scope.CHANNEL:
            self.scope_key = f"channel:{self.channel}"
        else:
            self.scope_key = f"campaign:{self.campaign_id}"
        self.scope_priority = self.SCOPE_PRIORITIES[self.scope]
        self.reason_priority = self.REASON_PRIORITIES[self.reason]
        self.clean()
        super().save(*args, **kwargs)

    @classmethod
    def create_for(
        cls,
        *,
        identifier,
        identifier_type,
        reason,
        scope=Scope.GLOBAL,
        channel="",
        campaign=None,
        created_by=None,
        source_reference="",
        expires_at=None,
    ):
        normalized = cls.normalize_identifier(identifier, identifier_type)
        if not normalized:
            raise ValidationError({"identifier": "抑制标识不能为空。"})
        return cls.objects.create(
            identifier_type=identifier_type,
            identifier_hash=_sha256(normalized),
            masked_identifier=cls._mask_identifier(normalized, identifier_type),
            scope=scope,
            channel=channel,
            campaign=campaign,
            reason=reason,
            created_by=created_by,
            source_reference=source_reference,
            expires_at=expires_at,
        )

    @classmethod
    def effective_for(
        cls,
        *,
        identifier,
        identifier_type,
        channel="",
        campaign=None,
        at=None,
    ):
        normalized = cls.normalize_identifier(identifier, identifier_type)
        if not normalized:
            return None
        scope_keys = [cls.Scope.GLOBAL]
        if channel:
            scope_keys.append(f"channel:{channel}")
        if campaign is not None:
            scope_keys.append(f"campaign:{campaign.pk}")
        at = at or timezone.now()
        return (
            cls.objects.filter(
                identifier_type=identifier_type,
                identifier_hash=_sha256(normalized),
                scope_key__in=scope_keys,
                is_active=True,
            )
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=at))
            .order_by("-scope_priority", "-reason_priority", "id")
            .first()
        )


class ConversationThread(TimestampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "进行中"
        NEEDS_HUMAN = "needs_human", "待人工接管"
        CONVERTED = "converted", "已转化"
        SUPPRESSED = "suppressed", "已停止自动触达"
        CLOSED = "closed", "已关闭"

    class ReplyClass(models.TextChoices):
        UNKNOWN = "unknown", "未分类"
        POSITIVE = "positive", "积极"
        CONSIDERING = "considering", "观望"
        REJECTED = "rejected", "拒绝"
        UNSUBSCRIBE = "unsubscribe", "退订"
        IRRELEVANT = "irrelevant", "无关"
        NEEDS_HUMAN = "needs_human", "需人工处理"

    external_key = models.CharField(max_length=255, unique=True, verbose_name="外部会话键")
    campaign = models.ForeignKey(
        MarketingCampaign,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="conversation_threads",
        verbose_name="营销活动",
    )
    audience_member = models.ForeignKey(
        AudienceMember,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="conversation_threads",
        verbose_name="受众成员",
    )
    customer = models.ForeignKey(
        "customer.Customer",
        on_delete=models.CASCADE,
        related_name="marketing_conversations",
        verbose_name="客户",
    )
    contact = models.ForeignKey(
        "customer.Contact",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="marketing_conversations",
        verbose_name="联系人",
    )
    channel = models.CharField(
        max_length=20,
        choices=MarketingJourneyStep.Channel.choices,
        verbose_name="最近渠道",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        verbose_name="状态",
    )
    reply_class = models.CharField(
        max_length=20,
        choices=ReplyClass.choices,
        default=ReplyClass.UNKNOWN,
        verbose_name="回复分类",
    )
    intent_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="意向评分",
    )
    next_action = models.TextField(blank=True, verbose_name="下一动作")
    last_message_at = models.DateTimeField(null=True, blank=True, verbose_name="最近消息时间")

    class Meta:
        verbose_name = "营销会话"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(
                fields=["status", "last_message_at"],
                name="mkt_thread_status_idx",
            ),
        ]
