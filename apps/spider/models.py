import hashlib
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Length, Trim
from django.db.models.lookups import GreaterThan
from django.utils import timezone


def validate_public_source_url(value, *, allow_blank=False):
    rendered = str(value or "").strip()
    if not rendered and allow_blank:
        return
    parsed = urlsplit(rendered)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValidationError("公开来源 URL 必须使用 http 或 https 协议。")


class Company(models.Model):
    name = models.CharField(max_length=255, unique=True, verbose_name="企业名称")
    legal_person = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        verbose_name="法定代表人")
    registered_capital = models.CharField(
        max_length=100, null=True, blank=True, verbose_name="注册资本")
    establishment_date = models.DateField(
        null=True, blank=True, verbose_name="成立日期")
    registration_status = models.CharField(
        max_length=100, null=True, blank=True, verbose_name="登记状态")
    business_scope = models.TextField(
        null=True, blank=True, verbose_name="经营范围")
    address = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name="注册地址")
    tianyancha_url = models.URLField(
        max_length=500,
        null=True,
        blank=True,
        verbose_name="天眼查链接")

    class Meta:
        verbose_name = "企业信息"
        verbose_name_plural = "企业信息"

    def __str__(self):
        return self.name


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        abstract = True


class AcquisitionTask(TimestampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        QUEUED = "queued", "排队中"
        PLANNING = "planning", "规划中"
        RUNNING = "running", "采集中"
        ENRICHING = "enriching", "补全中"
        QUALIFYING = "qualifying", "准入评估中"
        COMPLETED = "completed", "已完成"
        PARTIAL = "partial", "部分完成"
        FAILED = "failed", "失败"
        CANCELLED = "cancelled", "已取消"

    TRANSITIONS = {
        Status.DRAFT: {Status.QUEUED, Status.CANCELLED},
        Status.QUEUED: {Status.PLANNING, Status.CANCELLED},
        Status.PLANNING: {
            Status.RUNNING,
            Status.FAILED,
            Status.CANCELLED,
        },
        Status.RUNNING: {
            Status.ENRICHING,
            Status.FAILED,
            Status.CANCELLED,
        },
        Status.ENRICHING: {
            Status.QUALIFYING,
            Status.FAILED,
            Status.CANCELLED,
        },
        Status.QUALIFYING: {
            Status.COMPLETED,
            Status.PARTIAL,
            Status.FAILED,
            Status.CANCELLED,
        },
        Status.COMPLETED: set(),
        Status.PARTIAL: set(),
        Status.FAILED: set(),
        Status.CANCELLED: set(),
    }

    name = models.CharField(max_length=200, verbose_name="任务名称")
    target_description = models.TextField(verbose_name="目标客户描述")
    target_count = models.PositiveIntegerField(default=100, verbose_name="期望数量")
    target_spec = models.JSONField(default=dict, blank=True, verbose_name="目标条件")
    source_config = models.JSONField(default=dict, blank=True, verbose_name="来源配置")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="acquisition_tasks",
        verbose_name="创建人",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name="状态",
    )
    priority = models.PositiveSmallIntegerField(default=100, verbose_name="优先级")
    next_run_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="下次运行时间",
    )

    class Meta:
        verbose_name = "客户采集任务"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(
                fields=["status", "next_run_at"],
                name="spider_task_status_next_idx",
            ),
        ]

    def transition_to(self, new_status):
        new_status = str(new_status)
        if new_status not in self.Status.values:
            raise ValidationError({"status": f"未知的任务状态：{new_status}"})
        current_status = str(self.status)
        if new_status not in self.TRANSITIONS.get(current_status, set()):
            raise ValidationError(
                {"status": f"不允许从 {current_status} 转换为 {new_status}"}
            )

        updated_at = timezone.now()
        updated = type(self).objects.filter(
            pk=self.pk,
            status=current_status,
        ).update(status=new_status, updated_at=updated_at)
        if not updated:
            raise ValidationError({"status": "任务状态已发生变化，请刷新后重试。"})

        self.status = new_status
        self.updated_at = updated_at

    def __str__(self):
        return self.name


class AcquisitionRun(TimestampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "待运行"
        RUNNING = "running", "运行中"
        COMPLETED = "completed", "已完成"
        PARTIAL = "partial", "部分完成"
        FAILED = "failed", "失败"
        CANCELLED = "cancelled", "已取消"

    task = models.ForeignKey(
        AcquisitionTask,
        on_delete=models.CASCADE,
        related_name="runs",
        verbose_name="采集任务",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="状态",
    )
    attempt = models.PositiveIntegerField(default=1, verbose_name="尝试次数")
    lease_owner = models.CharField(max_length=200, blank=True, verbose_name="租约持有者")
    lease_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="租约过期时间",
    )
    heartbeat_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="最近心跳时间",
    )
    cancel_requested_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="请求取消时间",
    )
    cursor = models.JSONField(default=dict, blank=True, verbose_name="采集游标")
    progress = models.JSONField(default=dict, blank=True, verbose_name="运行进度")
    stats = models.JSONField(default=dict, blank=True, verbose_name="运行统计")
    error = models.TextField(blank=True, verbose_name="错误摘要")
    started_at = models.DateTimeField(null=True, blank=True, verbose_name="开始时间")
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name="结束时间")

    class Meta:
        verbose_name = "客户采集运行"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(
                fields=["status", "lease_expires_at"],
                name="spider_run_status_lease_idx",
            ),
        ]


class AcquisitionStep(TimestampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "待运行"
        RUNNING = "running", "运行中"
        COMPLETED = "completed", "已完成"
        SKIPPED = "skipped", "已跳过"
        FAILED = "failed", "失败"
        CANCELLED = "cancelled", "已取消"

    run = models.ForeignKey(
        AcquisitionRun,
        on_delete=models.CASCADE,
        related_name="steps",
        verbose_name="采集运行",
    )
    source_key = models.CharField(max_length=100, verbose_name="来源标识")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="状态",
    )
    attempt = models.PositiveIntegerField(default=0, verbose_name="尝试次数")
    cursor = models.JSONField(default=dict, blank=True, verbose_name="来源游标")
    stats = models.JSONField(default=dict, blank=True, verbose_name="步骤统计")
    error = models.TextField(blank=True, verbose_name="错误摘要")
    next_run_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="下次运行时间",
    )
    started_at = models.DateTimeField(null=True, blank=True, verbose_name="开始时间")
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name="结束时间")

    class Meta:
        verbose_name = "客户采集步骤"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=["run", "source_key"],
                name="spider_step_run_source_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "next_run_at"],
                name="spider_step_status_next_idx",
            ),
        ]


class SourceCircuitState(TimestampedModel):
    class State(models.TextChoices):
        CLOSED = "closed", "关闭"
        OPEN = "open", "打开"

    source_key = models.CharField(
        max_length=100,
        unique=True,
        verbose_name="来源标识",
    )
    failures = models.PositiveIntegerField(default=0, verbose_name="连续失败次数")
    state = models.CharField(
        max_length=20,
        choices=State.choices,
        default=State.CLOSED,
        verbose_name="熔断状态",
    )
    open_until = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="熔断结束时间",
    )
    last_error = models.TextField(blank=True, verbose_name="最近错误")

    class Meta:
        verbose_name = "采集来源熔断状态"
        verbose_name_plural = verbose_name


class SourceDocument(TimestampedModel):
    class Status(models.TextChoices):
        FETCHED = "fetched", "已获取"
        EXTRACTED = "extracted", "已提取"
        REJECTED = "rejected", "已拒绝"
        FAILED = "failed", "失败"

    step = models.ForeignKey(
        AcquisitionStep,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents",
        verbose_name="采集步骤",
    )
    source_key = models.CharField(max_length=100, verbose_name="来源标识")
    source_url = models.URLField(max_length=1000, verbose_name="来源 URL")
    identity_hash = models.CharField(
        max_length=64,
        unique=True,
        editable=False,
        verbose_name="来源身份哈希",
    )
    observed_at = models.DateTimeField(verbose_name="采集时间")
    content_hash = models.CharField(max_length=128, verbose_name="内容哈希")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.FETCHED,
        verbose_name="状态",
    )
    content_text = models.TextField(blank=True, verbose_name="裁剪后的公开文本")
    metadata = models.JSONField(default=dict, blank=True, verbose_name="来源元数据")
    source_record_key = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="来源记录标识",
    )

    class Meta:
        verbose_name = "来源文档"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(
                fields=["source_key", "source_record_key"],
                name="spider_doc_source_record_idx",
            ),
            models.Index(
                fields=["status", "observed_at"],
                name="spider_doc_status_seen_idx",
            ),
        ]

    @staticmethod
    def _normalize_identity_component(value):
        return (value or "").strip().casefold()

    @classmethod
    def _normalize_source_url(cls, value):
        parsed = urlsplit((value or "").strip())
        return urlunsplit(
            (
                parsed.scheme.casefold(),
                parsed.netloc.casefold(),
                parsed.path,
                parsed.query,
                "",
            )
        )

    def build_identity_hash(self):
        source_key = self._normalize_identity_component(self.source_key)
        source_record_key = self._normalize_identity_component(
            self.source_record_key
        )
        if source_record_key:
            source_identity = f"record:{source_record_key}"
        else:
            source_identity = f"url:{self._normalize_source_url(self.source_url)}"
        content_hash = self._normalize_identity_component(self.content_hash)
        identity = "\x1f".join((source_key, source_identity, content_hash))
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()

    def save(self, *args, **kwargs):
        validate_public_source_url(self.source_url)
        self.identity_hash = self.build_identity_hash()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                "identity_hash"
            }
        super().save(*args, **kwargs)


class EnterpriseProfile(TimestampedModel):
    customer = models.OneToOneField(
        "customer.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enterprise_profile",
        verbose_name="客户",
    )
    name = models.CharField(max_length=255, db_index=True, verbose_name="企业名称")
    normalized_name = models.CharField(
        max_length=255,
        blank=True,
        db_index=True,
        verbose_name="规范化企业名称",
    )
    former_names = models.TextField(blank=True, verbose_name="曾用名")
    unified_credit_code = models.CharField(
        max_length=32,
        null=True,
        blank=True,
        unique=True,
        verbose_name="统一社会信用代码",
    )
    registration_number = models.CharField(
        max_length=100, blank=True, verbose_name="注册号"
    )
    organization_code = models.CharField(
        max_length=100, blank=True, verbose_name="组织机构代码"
    )
    taxpayer_number = models.CharField(
        max_length=100, blank=True, verbose_name="纳税人识别号"
    )
    normalized_credit_code = models.CharField(
        max_length=32,
        blank=True,
        db_index=True,
        editable=False,
        verbose_name="规范化统一社会信用代码",
    )
    legal_person = models.CharField(max_length=100, blank=True, verbose_name="法定代表人")
    establishment_date = models.DateField(null=True, blank=True, verbose_name="成立日期")
    approval_date = models.DateField(null=True, blank=True, verbose_name="核准日期")
    registration_status = models.CharField(max_length=100, blank=True, verbose_name="登记状态")
    enterprise_type = models.CharField(max_length=100, blank=True, verbose_name="企业类型")
    registration_authority = models.CharField(
        max_length=255, blank=True, verbose_name="登记机关"
    )
    business_term = models.CharField(max_length=255, blank=True, verbose_name="营业期限")
    registered_capital = models.CharField(max_length=100, blank=True, verbose_name="注册资本")
    paid_in_capital = models.CharField(max_length=100, blank=True, verbose_name="实缴资本")
    registered_address = models.CharField(max_length=500, blank=True, verbose_name="注册地址")
    operating_address = models.CharField(max_length=500, blank=True, verbose_name="经营地址")
    industry_code = models.CharField(max_length=50, blank=True, verbose_name="国标行业代码")
    industry_name = models.CharField(max_length=200, blank=True, verbose_name="国标行业")
    company_size = models.CharField(max_length=100, blank=True, verbose_name="企业规模")
    insured_employee_count = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="参保人数",
    )
    taxpayer_qualification = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="纳税人资质",
    )
    business_scope = models.TextField(blank=True, verbose_name="经营范围")
    website = models.URLField(max_length=1000, blank=True, verbose_name="官网")
    source_urls = models.JSONField(default=list, blank=True, verbose_name="采集来源 URL")
    extended_fields = models.JSONField(
        default=dict, blank=True, verbose_name="扩展公开字段"
    )
    filing_domain = models.CharField(
        max_length=255,
        blank=True,
        db_index=True,
        verbose_name="备案主域名",
    )
    completeness = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
        verbose_name="完整度",
    )
    confidence = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
        verbose_name="可信度",
    )
    marketing_eligible = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="可营销",
    )
    last_refreshed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="最后刷新时间",
    )

    class Meta:
        verbose_name = "企业档案"
        verbose_name_plural = verbose_name
        constraints = [
            models.CheckConstraint(
                condition=models.Q(completeness__gte=0)
                & models.Q(completeness__lte=1),
                name="spider_profile_completeness_range",
            ),
            models.CheckConstraint(
                condition=models.Q(confidence__gte=0)
                & models.Q(confidence__lte=1),
                name="spider_profile_confidence_range",
            ),
        ]

    def save(self, *args, **kwargs):
        from apps.spider.services.entity_resolution import (
            normalize_company_name,
            normalize_credit_code,
            normalize_domain,
        )

        normalized_code = (self.unified_credit_code or "").strip()
        self.unified_credit_code = normalized_code or None
        self.normalized_name = normalize_company_name(self.name)
        self.normalized_credit_code = normalize_credit_code(normalized_code)
        self.filing_domain = normalize_domain(self.filing_domain)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                "unified_credit_code",
                "normalized_name",
                "normalized_credit_code",
                "filing_domain",
            }
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class EnterpriseIdentityLock(TimestampedModel):
    identity_hash = models.CharField(
        max_length=64,
        unique=True,
        editable=False,
        verbose_name="企业身份哈希",
    )
    identity_key = models.CharField(max_length=512, verbose_name="企业身份键")

    class Meta:
        verbose_name = "企业身份锁"
        verbose_name_plural = verbose_name


class FieldEvidence(TimestampedModel):
    profile = models.ForeignKey(
        EnterpriseProfile,
        on_delete=models.CASCADE,
        related_name="field_evidence",
        verbose_name="企业档案",
    )
    document = models.ForeignKey(
        SourceDocument,
        on_delete=models.CASCADE,
        related_name="field_evidence",
        verbose_name="来源文档",
    )
    field_name = models.CharField(max_length=100, verbose_name="字段名")
    field_value = models.TextField(verbose_name="字段值")
    field_value_hash = models.CharField(
        max_length=64,
        editable=False,
        verbose_name="字段值哈希",
    )
    evidence_snippet = models.TextField(blank=True, verbose_name="证据片段")
    confidence = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
        verbose_name="置信度",
    )
    observed_at = models.DateTimeField(verbose_name="采集时间")
    is_current = models.BooleanField(default=True, verbose_name="当前证据")
    is_conflicting = models.BooleanField(default=False, verbose_name="冲突证据")

    class Meta:
        verbose_name = "字段证据"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "profile",
                    "document",
                    "field_name",
                    "field_value_hash",
                ],
                name="spider_evidence_value_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(confidence__gte=0)
                & models.Q(confidence__lte=1),
                name="spider_evidence_confidence_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["profile", "field_name", "is_current"],
                name="spider_evidence_current_idx",
            ),
        ]

    @staticmethod
    def build_field_value_hash(value):
        rendered = "" if value is None else str(value)
        return hashlib.sha256(rendered.encode("utf-8")).hexdigest()

    def save(self, *args, **kwargs):
        self.field_value_hash = self.build_field_value_hash(self.field_value)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                "field_value_hash"
            }
        super().save(*args, **kwargs)


class EnterpriseRecord(TimestampedModel):
    profile = models.ForeignKey(
        EnterpriseProfile,
        on_delete=models.CASCADE,
        related_name="%(class)ss",
        verbose_name="企业档案",
    )
    source_document = models.ForeignKey(
        SourceDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="%(class)ss",
        verbose_name="来源文档",
    )
    source_record_key = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name="来源记录标识",
    )
    source_url = models.URLField(max_length=1000, blank=True, verbose_name="来源 URL")
    observed_at = models.DateTimeField(null=True, blank=True, verbose_name="采集时间")

    class Meta:
        abstract = True
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "source_document", "source_record_key"],
                name="spider_%(class)s_retry_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        source_document__isnull=True,
                        source_record_key__isnull=True,
                    )
                    | models.Q(
                        source_document__isnull=False,
                        source_record_key__isnull=False,
                    )
                ),
                name="spider_%(class)s_retry_pair",
            ),
        ]

    def save(self, *args, **kwargs):
        validate_public_source_url(self.source_url, allow_blank=True)
        normalized_key = (self.source_record_key or "").strip()
        self.source_record_key = normalized_key or None
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                "source_record_key"
            }
        super().save(*args, **kwargs)


class EnterpriseContact(EnterpriseRecord):
    class Type(models.TextChoices):
        BUSINESS = "business", "业务"
        SALES = "sales", "销售"
        PROCUREMENT = "procurement", "采购"
        RECRUITMENT = "recruitment", "招聘"
        MANAGEMENT = "management", "管理层"
        OTHER = "other", "其他"

    class VerificationStatus(models.TextChoices):
        UNVERIFIED = "unverified", "未验证"
        VERIFIED = "verified", "已验证"
        INVALID = "invalid", "无效"
        CONFLICTING = "conflicting", "冲突"

    name = models.CharField(max_length=100, blank=True, verbose_name="姓名")
    position = models.CharField(max_length=100, blank=True, verbose_name="职位")
    phone = models.CharField(max_length=100, blank=True, verbose_name="电话")
    email = models.EmailField(max_length=255, blank=True, verbose_name="邮箱")
    type = models.CharField(
        max_length=20,
        choices=Type.choices,
        default=Type.BUSINESS,
        verbose_name="联系人类型",
    )
    public_purpose = models.CharField(max_length=255, blank=True, verbose_name="公开业务用途")
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UNVERIFIED,
        verbose_name="验证状态",
    )
    confidence = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
        verbose_name="置信度",
    )

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业联系人"
        verbose_name_plural = verbose_name
        constraints = EnterpriseRecord.Meta.constraints + [
            models.CheckConstraint(
                condition=GreaterThan(
                    Length(Trim(models.F("source_url"))),
                    0,
                ),
                name="spider_contact_source_url_not_empty",
            ),
            models.CheckConstraint(
                condition=GreaterThan(
                    Length(Trim(models.F("public_purpose"))),
                    0,
                ),
                name="spider_contact_purpose_not_empty",
            ),
            models.CheckConstraint(
                condition=(
                    GreaterThan(Length(Trim(models.F("name"))), 0)
                    | GreaterThan(Length(Trim(models.F("phone"))), 0)
                    | GreaterThan(Length(Trim(models.F("email"))), 0)
                ),
                name="spider_contact_public_identity",
            ),
            models.CheckConstraint(
                condition=models.Q(confidence__gte=0)
                & models.Q(confidence__lte=1),
                name="spider_contact_confidence_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["profile", "verification_status"],
                name="spider_contact_verify_idx",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if not (self.source_url or "").strip():
            errors["source_url"] = "联系人必须提供公开来源 URL。"
        if not (self.public_purpose or "").strip():
            errors["public_purpose"] = "联系人必须说明公开业务用途。"
        if not any(
            (value or "").strip() for value in (self.name, self.phone, self.email)
        ):
            errors["name"] = "联系人必须提供姓名、电话或邮箱中的至少一项。"
        if errors:
            raise ValidationError(errors)


class EnterpriseShareholder(EnterpriseRecord):
    name = models.CharField(max_length=255, verbose_name="股东名称")
    ownership_ratio = models.DecimalField(
        max_digits=7,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="持股比例",
    )
    subscribed_capital = models.CharField(max_length=100, blank=True, verbose_name="认缴额")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业股东"
        verbose_name_plural = verbose_name
        constraints = EnterpriseRecord.Meta.constraints + [
            models.CheckConstraint(
                condition=(
                    models.Q(ownership_ratio__isnull=True)
                    | (
                        models.Q(ownership_ratio__gte=0)
                        & models.Q(ownership_ratio__lte=100)
                    )
                ),
                name="spider_shareholder_ownership_range",
            ),
        ]
        indexes = [models.Index(fields=["profile", "name"], name="spider_shareholder_name_idx")]


class EnterpriseKeyPerson(EnterpriseRecord):
    name = models.CharField(max_length=100, verbose_name="姓名")
    position = models.CharField(max_length=100, blank=True, verbose_name="职位")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业主要人员"
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=["profile", "name"], name="spider_key_person_name_idx")]


class EnterpriseTender(EnterpriseRecord):
    project_name = models.CharField(max_length=500, verbose_name="项目名称")
    tender_date = models.DateField(null=True, blank=True, verbose_name="项目日期")
    purchaser = models.CharField(max_length=255, blank=True, verbose_name="采购单位")
    winning_bidder = models.CharField(max_length=255, blank=True, verbose_name="中标单位")
    amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="金额",
    )
    contact_name = models.CharField(max_length=100, blank=True, verbose_name="联系人")
    contact_phone = models.CharField(max_length=100, blank=True, verbose_name="联系电话")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业招投标记录"
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=["profile", "tender_date"], name="spider_tender_date_idx")]


class EnterpriseJobPosting(EnterpriseRecord):
    title = models.CharField(max_length=255, verbose_name="岗位")
    salary = models.CharField(max_length=100, blank=True, verbose_name="薪资")
    education = models.CharField(max_length=100, blank=True, verbose_name="学历")
    experience = models.CharField(max_length=100, blank=True, verbose_name="经验")
    location = models.CharField(max_length=255, blank=True, verbose_name="地区")
    status = models.CharField(max_length=50, blank=True, verbose_name="状态")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业招聘信息"
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=["profile", "status"], name="spider_job_status_idx")]


class EnterpriseNews(EnterpriseRecord):
    title = models.CharField(max_length=500, verbose_name="标题")
    published_at = models.DateTimeField(null=True, blank=True, verbose_name="发布日期")
    sentiment = models.CharField(max_length=50, blank=True, verbose_name="情感")
    risk_tag = models.CharField(max_length=100, blank=True, verbose_name="风险标签")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业新闻"
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=["profile", "published_at"], name="spider_news_date_idx")]


class EnterpriseIPAsset(EnterpriseRecord):
    asset_type = models.CharField(max_length=50, verbose_name="资产类型")
    name = models.CharField(max_length=500, verbose_name="名称")
    registration_number = models.CharField(max_length=100, blank=True, verbose_name="登记号")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业知识产权"
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=["profile", "asset_type"], name="spider_ip_asset_type_idx")]


class EnterpriseFiling(EnterpriseRecord):
    website_name = models.CharField(max_length=255, blank=True, verbose_name="网站名称")
    domain = models.CharField(max_length=255, verbose_name="域名")
    filing_number = models.CharField(max_length=100, blank=True, verbose_name="备案号")
    status = models.CharField(max_length=100, blank=True, verbose_name="备案状态")
    filing_subject = models.CharField(max_length=255, blank=True, verbose_name="备案主体")
    subject_type = models.CharField(max_length=100, blank=True, verbose_name="主体类型")
    responsible_person = models.CharField(max_length=100, blank=True, verbose_name="网站负责人")
    responsible_phone = models.CharField(max_length=100, blank=True, verbose_name="负责人电话")
    responsible_email = models.EmailField(max_length=255, blank=True, verbose_name="负责人邮箱")
    first_filed_date = models.DateField(null=True, blank=True, verbose_name="首次备案日期")
    review_date = models.DateField(null=True, blank=True, verbose_name="审核日期")
    change_date = models.DateField(null=True, blank=True, verbose_name="变更日期")
    expiry_date = models.DateField(null=True, blank=True, verbose_name="失效日期")
    is_current = models.BooleanField(default=True, db_index=True, verbose_name="当前备案")
    change_type = models.CharField(max_length=100, blank=True, verbose_name="变更类型")

    @property
    def extra_fields(self):
        return {
            item.name: item.value
            for item in self.extra_field_rows.all()
        }

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业备案"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "domain"], name="spider_filing_domain_idx"),
            models.Index(fields=["profile", "is_current"], name="spider_filing_current_idx"),
        ]


class EnterpriseFilingExtraField(TimestampedModel):
    filing = models.ForeignKey(
        EnterpriseFiling,
        on_delete=models.CASCADE,
        related_name="extra_field_rows",
        verbose_name="企业备案",
    )
    name = models.CharField(max_length=255, verbose_name="字段名称")
    value = models.TextField(verbose_name="字段值")

    class Meta:
        verbose_name = "企业备案扩展字段"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=["filing", "name"],
                name="spider_filing_extra_field_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["filing", "name"], name="spider_filing_extra_idx"),
        ]


class EnterpriseWebsiteResolution(EnterpriseRecord):
    domain = models.CharField(max_length=255, verbose_name="解析域名")
    ip_address = models.GenericIPAddressField(protocol="both", unpack_ipv4=True, verbose_name="IP地址")
    ip_version = models.CharField(max_length=10, blank=True, verbose_name="IP版本")
    operator = models.CharField(max_length=255, blank=True, verbose_name="归属运营商")
    country = models.CharField(max_length=100, blank=True, verbose_name="国家")
    region = models.CharField(max_length=100, blank=True, verbose_name="地区")
    province = models.CharField(max_length=100, blank=True, verbose_name="省份")
    city = models.CharField(max_length=100, blank=True, verbose_name="城市")
    is_current = models.BooleanField(default=True, db_index=True, verbose_name="当前解析")
    resolved_at = models.DateTimeField(null=True, blank=True, verbose_name="解析时间")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业网站解析"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "domain"], name="spider_resolution_domain_idx"),
            models.Index(fields=["profile", "ip_address"], name="spider_resolution_ip_idx"),
        ]


class EnterpriseFinancing(EnterpriseRecord):
    round = models.CharField(max_length=100, blank=True, verbose_name="融资轮次")
    financing_date = models.DateField(null=True, blank=True, verbose_name="融资日期")
    amount = models.CharField(max_length=100, blank=True, verbose_name="融资金额")
    investor_name = models.CharField(max_length=255, blank=True, verbose_name="投资方")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业融资"
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=["profile", "financing_date"], name="spider_financing_date_idx")]


class EnterpriseCertificate(EnterpriseRecord):
    name = models.CharField(max_length=255, verbose_name="证书或许可名称")
    certificate_number = models.CharField(max_length=100, blank=True, verbose_name="证书编号")
    valid_from = models.DateField(null=True, blank=True, verbose_name="生效日期")
    valid_until = models.DateField(null=True, blank=True, verbose_name="有效期至")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业证书许可"
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=["profile", "valid_until"], name="spider_cert_valid_until_idx")]


class EnterpriseDigitalProduct(EnterpriseRecord):
    product_type = models.CharField(max_length=50, verbose_name="产品类型")
    name = models.CharField(max_length=255, verbose_name="名称")
    public_url = models.URLField(max_length=1000, blank=True, verbose_name="公开链接")
    public_account = models.CharField(max_length=255, blank=True, verbose_name="公开账号")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业数字产品"
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=["profile", "product_type"], name="spider_digital_type_idx")]


class EnterpriseSoftwareCopyright(EnterpriseRecord):
    name = models.CharField(max_length=500, verbose_name="软件全称")
    short_name = models.CharField(max_length=255, blank=True, verbose_name="软件简称")
    version = models.CharField(max_length=100, blank=True, verbose_name="版本号")
    registration_number = models.CharField(max_length=100, blank=True, verbose_name="登记号")
    classification_number = models.CharField(max_length=100, blank=True, verbose_name="分类号")
    development_date = models.DateField(null=True, blank=True, verbose_name="开发完成日期")
    first_publication_date = models.DateField(null=True, blank=True, verbose_name="首次发表日期")
    approval_date = models.DateField(null=True, blank=True, verbose_name="登记批准日期")
    copyright_owner = models.CharField(max_length=500, blank=True, verbose_name="著作权人")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业软件著作权"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "registration_number"], name="spider_soft_reg_idx"),
        ]


class EnterprisePatent(EnterpriseRecord):
    name = models.CharField(max_length=500, verbose_name="专利名称")
    patent_type = models.CharField(max_length=100, blank=True, verbose_name="专利类型")
    application_number = models.CharField(max_length=100, blank=True, verbose_name="申请号")
    publication_number = models.CharField(max_length=100, blank=True, verbose_name="公开号")
    application_date = models.DateField(null=True, blank=True, verbose_name="申请日")
    publication_date = models.DateField(null=True, blank=True, verbose_name="公开日")
    grant_date = models.DateField(null=True, blank=True, verbose_name="授权日")
    applicant = models.CharField(max_length=500, blank=True, verbose_name="申请人")
    inventor = models.CharField(max_length=500, blank=True, verbose_name="发明人")
    legal_status = models.CharField(max_length=100, blank=True, verbose_name="法律状态")
    ipc_classification = models.CharField(max_length=255, blank=True, verbose_name="IPC分类")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业专利"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "application_number"], name="spider_patent_app_idx"),
        ]


class EnterpriseTrademark(EnterpriseRecord):
    name = models.CharField(max_length=500, verbose_name="商标名称")
    application_number = models.CharField(max_length=100, blank=True, verbose_name="申请号")
    registration_number = models.CharField(max_length=100, blank=True, verbose_name="注册号")
    international_class = models.CharField(max_length=100, blank=True, verbose_name="国际分类")
    application_date = models.DateField(null=True, blank=True, verbose_name="申请日期")
    preliminary_announcement_date = models.DateField(null=True, blank=True, verbose_name="初审公告日期")
    registration_announcement_date = models.DateField(null=True, blank=True, verbose_name="注册公告日期")
    exclusive_right_period = models.CharField(max_length=255, blank=True, verbose_name="专用权期限")
    applicant = models.CharField(max_length=500, blank=True, verbose_name="申请人")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")
    image_url = models.URLField(max_length=1000, blank=True, verbose_name="商标图片")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业商标"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "registration_number"], name="spider_tm_reg_idx"),
        ]


class EnterpriseAppStoreListing(EnterpriseRecord):
    name = models.CharField(max_length=255, verbose_name="应用名称")
    package_id = models.CharField(max_length=255, blank=True, verbose_name="包名或Bundle ID")
    platform = models.CharField(max_length=50, blank=True, verbose_name="平台")
    marketplace = models.CharField(max_length=100, blank=True, verbose_name="应用市场")
    developer = models.CharField(max_length=500, blank=True, verbose_name="开发者")
    category = models.CharField(max_length=100, blank=True, verbose_name="应用分类")
    version = models.CharField(max_length=100, blank=True, verbose_name="当前版本")
    release_date = models.DateField(null=True, blank=True, verbose_name="发布日期")
    updated_date = models.DateField(null=True, blank=True, verbose_name="更新时间")
    download_count = models.CharField(max_length=100, blank=True, verbose_name="下载量")
    rating = models.CharField(max_length=50, blank=True, verbose_name="评分")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")
    detail_url = models.URLField(max_length=1000, blank=True, verbose_name="应用详情链接")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业App应用市场记录"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "marketplace", "package_id"], name="spider_app_market_idx"),
        ]


class EnterpriseRelationship(EnterpriseRecord):
    class RelationshipType(models.TextChoices):
        INVESTMENT = "investment", "对外投资"
        BRANCH = "branch", "分支机构"
        PARENT = "parent", "上级企业"
        BENEFICIAL_OWNER = "beneficial-owner", "最终受益人"
        ACTUAL_CONTROLLER = "actual-controller", "实际控制人"
        AFFILIATE = "affiliate", "关联企业"
        KEY_PERSON_EMPLOYMENT = "key-person-employment", "主要人员任职"
        OTHER = "other", "其他关系"

    relationship_type = models.CharField(
        max_length=50,
        choices=RelationshipType.choices,
        default=RelationshipType.OTHER,
        db_index=True,
        verbose_name="关系类型",
    )
    name = models.CharField(max_length=500, verbose_name="关联主体")
    unified_credit_code = models.CharField(max_length=32, blank=True, verbose_name="统一社会信用代码")
    legal_person = models.CharField(max_length=100, blank=True, verbose_name="法定代表人")
    ownership_ratio = models.DecimalField(
        max_digits=7,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="持股比例",
    )
    subscribed_capital = models.CharField(max_length=100, blank=True, verbose_name="认缴出资")
    invested_amount = models.CharField(max_length=100, blank=True, verbose_name="投资金额")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")
    address = models.CharField(max_length=500, blank=True, verbose_name="关联主体地址")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业关系"
        verbose_name_plural = verbose_name
        constraints = EnterpriseRecord.Meta.constraints + [
            models.CheckConstraint(
                condition=(
                    models.Q(ownership_ratio__isnull=True)
                    | (models.Q(ownership_ratio__gte=0) & models.Q(ownership_ratio__lte=100))
                ),
                name="spider_relationship_ownership_range",
            ),
        ]
        indexes = [
            models.Index(fields=["profile", "relationship_type"], name="spider_relation_type_idx"),
            models.Index(fields=["profile", "name"], name="spider_relation_name_idx"),
        ]


class EnterpriseAnnualReport(EnterpriseRecord):
    report_year = models.PositiveSmallIntegerField(verbose_name="报告年度")
    report_date = models.DateField(null=True, blank=True, verbose_name="报告日期")
    assets = models.CharField(max_length=100, blank=True, verbose_name="资产总额")
    liabilities = models.CharField(max_length=100, blank=True, verbose_name="负债总额")
    revenue = models.CharField(max_length=100, blank=True, verbose_name="营业收入")
    profit = models.CharField(max_length=100, blank=True, verbose_name="利润总额")
    tax = models.CharField(max_length=100, blank=True, verbose_name="纳税总额")
    employee_count = models.PositiveIntegerField(null=True, blank=True, verbose_name="从业人数")
    social_security_count = models.PositiveIntegerField(null=True, blank=True, verbose_name="社保人数")
    websites = models.JSONField(default=list, blank=True, verbose_name="年报网站")
    status = models.CharField(max_length=100, blank=True, verbose_name="年报状态")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业年度报告"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "report_year"], name="spider_annual_year_idx"),
        ]


class EnterpriseLegalRisk(EnterpriseRecord):
    risk_type = models.CharField(max_length=50, db_index=True, verbose_name="风险类型")
    title = models.CharField(max_length=500, verbose_name="风险标题")
    case_number = models.CharField(max_length=255, blank=True, verbose_name="案号或文书号")
    court = models.CharField(max_length=255, blank=True, verbose_name="法院或机关")
    filing_date = models.DateField(null=True, blank=True, verbose_name="立案日期")
    decision_date = models.DateField(null=True, blank=True, verbose_name="决定日期")
    amount = models.CharField(max_length=100, blank=True, verbose_name="涉案金额")
    subject = models.CharField(max_length=500, blank=True, verbose_name="相关主体")
    status = models.CharField(max_length=100, blank=True, verbose_name="风险状态")
    content = models.TextField(blank=True, verbose_name="风险内容")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业司法风险"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "risk_type"], name="spider_legal_risk_type_idx"),
            models.Index(fields=["profile", "decision_date"], name="spider_legal_risk_date_idx"),
        ]


class EnterpriseWebAsset(EnterpriseRecord):
    class AssetType(models.TextChoices):
        DOMAIN = "domain", "域名"
        SUBDOMAIN = "subdomain", "子域名"
        SSL = "ssl", "SSL证书"
        CDN = "cdn", "CDN"
        HOSTING = "hosting", "主机或云服务"
        TECHNOLOGY = "technology", "网站技术栈"
        OTHER = "other", "其他网站资产"

    asset_type = models.CharField(
        max_length=30,
        choices=AssetType.choices,
        default=AssetType.OTHER,
        db_index=True,
        verbose_name="资产类型",
    )
    name = models.CharField(max_length=500, verbose_name="资产名称")
    domain = models.CharField(max_length=255, blank=True, db_index=True, verbose_name="域名")
    url = models.URLField(max_length=1000, blank=True, verbose_name="公开链接")
    endpoint = models.CharField(max_length=500, blank=True, verbose_name="解析端点")
    provider = models.CharField(max_length=255, blank=True, verbose_name="服务商")
    operator = models.CharField(max_length=255, blank=True, verbose_name="运营商")
    asn = models.CharField(max_length=100, blank=True, verbose_name="ASN")
    certificate_issuer = models.CharField(max_length=255, blank=True, verbose_name="证书颁发机构")
    valid_from = models.DateField(null=True, blank=True, verbose_name="生效日期")
    valid_until = models.DateField(null=True, blank=True, verbose_name="有效期至")
    technology = models.CharField(max_length=500, blank=True, verbose_name="技术栈")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业网站资产"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "asset_type"], name="spider_web_asset_type_idx"),
            models.Index(fields=["profile", "domain"], name="spider_web_asset_domain_idx"),
        ]


class EnterprisePublicChannel(EnterpriseRecord):
    channel_type = models.CharField(max_length=50, db_index=True, verbose_name="渠道类型")
    platform = models.CharField(max_length=100, blank=True, verbose_name="平台")
    name = models.CharField(max_length=255, verbose_name="账号或渠道名称")
    account_id = models.CharField(max_length=255, blank=True, verbose_name="账号标识")
    url = models.URLField(max_length=1000, blank=True, verbose_name="公开链接")
    followers = models.CharField(max_length=100, blank=True, verbose_name="粉丝或订阅量")
    verified = models.BooleanField(null=True, blank=True, verbose_name="是否认证")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业公开渠道"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(fields=["profile", "channel_type"], name="spider_channel_type_idx"),
            models.Index(fields=["profile", "platform"], name="spider_channel_platform_idx"),
        ]


class EnterprisePublicRecord(EnterpriseRecord):
    class Category(models.TextChoices):
        BRANCH = "branch", "分支机构"
        CHANGE = "change", "工商变更"
        EQUITY_CHANGE = "equity-change", "股权变更"
        DEREGISTRATION = "deregistration", "注销或吊销"
        LICENSE = "license", "行政许可"
        PENALTY = "penalty", "行政处罚"
        INSPECTION = "inspection", "抽查检查"
        ABNORMAL = "abnormal", "经营异常"
        SERIOUS_ILLEGAL = "serious-illegal", "严重违法"
        JUDICIAL_CASE = "judicial-case", "司法案件"
        COURT_ANNOUNCEMENT = "court-announcement", "法院公告"
        ENFORCEMENT = "enforcement", "被执行信息"
        DISHONEST = "dishonest", "失信信息"
        JUDICIAL_AUCTION = "judicial-auction", "司法拍卖"
        CONSUMPTION_LIMIT = "consumption-limit", "限制消费"
        EQUITY_FREEZE = "equity-freeze", "股权冻结"
        TAX_ARREARS = "tax-arrears", "欠税公告"
        TAX_CREDIT = "tax-credit", "纳税信用"
        SOCIAL_SECURITY = "social-security", "社保信息"
        BOND = "bond", "债券信息"
        EQUITY_PLEDGE = "equity-pledge", "股权出质"
        CHATTEL_MORTGAGE = "chattel-mortgage", "动产抵押"
        INVESTMENT = "investment", "对外投资"
        GUARANTEE = "guarantee", "对外担保"
        CUSTOMS = "customs", "海关信息"
        ENVIRONMENTAL = "environmental", "环保信息"
        LAND = "land", "土地信息"
        OTHER = "other", "其他公开记录"

    category = models.CharField(
        max_length=50,
        choices=Category.choices,
        default=Category.OTHER,
        db_index=True,
        verbose_name="记录类别",
    )
    title = models.CharField(max_length=500, verbose_name="记录标题")
    record_date = models.DateField(null=True, blank=True, db_index=True, verbose_name="记录日期")
    status = models.CharField(max_length=100, blank=True, verbose_name="状态")
    amount = models.CharField(max_length=100, blank=True, verbose_name="金额")
    counterparty = models.CharField(max_length=500, blank=True, verbose_name="相关方")
    content = models.TextField(blank=True, verbose_name="记录内容")
    extra_fields = models.JSONField(default=dict, blank=True, verbose_name="扩展字段")

    class Meta(EnterpriseRecord.Meta):
        verbose_name = "企业扩展公开记录"
        verbose_name_plural = verbose_name
        indexes = [
            models.Index(
                fields=["profile", "category", "record_date"],
                name="spider_public_record_idx",
            ),
        ]
