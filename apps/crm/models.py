from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, models, router, transaction
from django.db.models import F, Sum
from django.db.models.functions import Round
from django.utils import timezone


MONEY_QUANTUM = Decimal('0.01')


def _money(value):
    return Decimal(str(value)).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def _nonnegative_money(value):
    return max(_money(value), Decimal('0.00'))


class CRMQuerySet(models.QuerySet):
    def active(self):
        return self.filter(deleted_at__isnull=True)

    def deleted(self):
        return self.filter(deleted_at__isnull=False)


class CRMManager(models.Manager.from_queryset(CRMQuerySet)):
    pass


class CRMActiveManager(CRMManager):
    def get_queryset(self):
        return super().get_queryset().active()


class CRMImmutableError(RuntimeError):
    """历史记录不允许通过 ORM 修改或删除。"""


class SoftDeleteConflictError(RuntimeError):
    """软删除关系恢复后会违反当前活动关系唯一性的错误。"""


class OptimisticLockError(RuntimeError):
    """商机版本已被其他事务推进。"""


class CRMAppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise CRMImmutableError('追加写模型禁止 QuerySet.update')

    def delete(self):
        raise CRMImmutableError('追加写模型禁止 QuerySet.delete')

    def bulk_update(self, objs, fields, batch_size=None):
        raise CRMImmutableError('追加写模型禁止 bulk_update')


class CRMAppendOnlyManager(models.Manager.from_queryset(CRMAppendOnlyQuerySet)):
    pass


class CRMFrozenQuerySet(models.QuerySet):
    frozen_fields = frozenset()

    def update(self, **kwargs):
        if self.frozen_fields.intersection(kwargs):
            raise CRMImmutableError('对象身份字段不可修改')
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        if self.frozen_fields.intersection(fields):
            raise CRMImmutableError('对象身份字段不可修改')
        return super().bulk_update(objs, fields, batch_size=batch_size)


class CRMEventQuerySet(CRMFrozenQuerySet):
    frozen_fields = frozenset({'event_type', 'aggregate_type', 'aggregate_id', 'payload', 'idempotency_key'})


class AutomationExecutionQuerySet(CRMFrozenQuerySet):
    frozen_fields = frozenset({'rule', 'rule_id', 'event', 'event_id', 'idempotency_key', 'input_snapshot'})


class CRMEventManager(models.Manager.from_queryset(CRMEventQuerySet)):
    pass


class AutomationExecutionManager(models.Manager.from_queryset(AutomationExecutionQuerySet)):
    pass


class AutomationRuleQuerySet(CRMQuerySet):
    immutable_fields = frozenset({
        'code', 'name', 'trigger_type', 'version', 'conditions', 'actions',
        'created_by', 'created_by_id',
    })

    def update(self, **kwargs):
        if (
            (self.immutable_fields.intersection(kwargs) or 'status' in kwargs)
            and self.exclude(status='draft').exists()
        ):
            raise CRMImmutableError('已发布自动化规则版本不可修改')
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        object_ids = [obj.pk for obj in objs if obj.pk]
        if (
            (self.immutable_fields.intersection(fields) or 'status' in fields)
            and self.model._base_manager.filter(pk__in=object_ids).exclude(status='draft').exists()
        ):
            raise CRMImmutableError('已发布自动化规则版本不可修改')
        return super().bulk_update(objs, fields, batch_size=batch_size)

    def delete(self):
        if self.exclude(status='draft').exists():
            raise CRMImmutableError('已发布自动化规则版本不可删除')
        return super().delete()


class AutomationRuleManager(models.Manager.from_queryset(AutomationRuleQuerySet)):
    pass


class LeadQuerySet(CRMQuerySet):
    protected_fields = frozenset({
        'status', 'converted_at', 'converted_customer', 'converted_customer_id',
        'converted_contact', 'converted_contact_id',
    })

    def update(self, **kwargs):
        if self.protected_fields.intersection(kwargs):
            raise CRMImmutableError('线索转化字段必须通过实例校验更新')
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        if self.protected_fields.intersection(fields):
            raise CRMImmutableError('线索转化字段禁止 bulk_update')
        return super().bulk_update(objs, fields, batch_size=batch_size)


class LeadManager(models.Manager.from_queryset(LeadQuerySet)):
    pass


class LeadActiveManager(LeadManager):
    def get_queryset(self):
        return super().get_queryset().active()


class OpportunityQuerySet(CRMQuerySet):
    def update(self, **kwargs):
        raise CRMImmutableError('商机必须通过 optimistic_update 更新')

    def bulk_update(self, objs, fields, batch_size=None):
        raise CRMImmutableError('商机禁止 bulk_update')

    def optimistic_update(self, pk, expected_version, **changes):
        forbidden = {'id', 'pk', 'version', 'created_at', 'updated_at'}
        if forbidden.intersection(changes):
            raise CRMImmutableError('商机版本和系统字段不能直接更新')
        if not changes:
            return expected_version

        current = self.filter(pk=pk).first()
        if current is None or current.version != expected_version:
            raise OptimisticLockError('商机版本已过期')

        db_changes = {}
        for name, value in changes.items():
            field_name = name[:-3] if name.endswith('_id') else name
            try:
                field = self.model._meta.get_field(field_name)
            except FieldDoesNotExist as exc:
                raise ValueError(f'未知商机字段: {name}') from exc
            if field.primary_key or not field.concrete:
                raise ValueError(f'商机字段不可更新: {name}')
            setattr(current, name, value)
            if name.endswith('_id') and field.is_relation:
                current._state.fields_cache.pop(field.name, None)
            db_changes[name] = value

        current.full_clean(validate_constraints=False)
        db_changes['version'] = F('version') + 1
        db_changes['updated_at'] = timezone.now()
        updated = models.QuerySet.update(
            self.filter(pk=pk, version=expected_version), **db_changes
        )
        if updated != 1:
            raise OptimisticLockError('商机版本已过期')
        return expected_version + 1


class OpportunityManager(models.Manager.from_queryset(OpportunityQuerySet)):
    pass


class OpportunityActiveManager(OpportunityManager):
    def get_queryset(self):
        return super().get_queryset().active()


class OpportunityProductQuerySet(CRMQuerySet):
    def update(self, **kwargs):
        raise CRMImmutableError('商机产品禁止 QuerySet.update')

    def delete(self):
        raise CRMImmutableError('商机产品禁止 QuerySet.delete，请逐条删除以同步商机金额')

    def bulk_update(self, objs, fields, batch_size=None):
        raise CRMImmutableError('商机产品禁止 bulk_update')

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False,
                    update_conflicts=False, update_fields=None, unique_fields=None):
        raise CRMImmutableError('商机产品禁止 bulk_create，请逐条保存以同步商机金额')


class OpportunityProductManager(models.Manager.from_queryset(OpportunityProductQuerySet)):
    pass


class OpportunityProductActiveManager(OpportunityProductManager):
    def get_queryset(self):
        return super().get_queryset().active()


class QuoteQuerySet(CRMQuerySet):
    derived_fields = frozenset({
        'subtotal', 'discount_amount', 'tax_amount', 'total_amount',
    })

    def update(self, **kwargs):
        if self.derived_fields.intersection(kwargs):
            raise CRMImmutableError('报价汇总金额只能由报价行同步')
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        if self.derived_fields.intersection(fields):
            raise CRMImmutableError('报价汇总金额禁止 bulk_update')
        return super().bulk_update(objs, fields, batch_size=batch_size)


class QuoteManager(models.Manager.from_queryset(QuoteQuerySet)):
    pass


class QuoteActiveManager(QuoteManager):
    def get_queryset(self):
        return super().get_queryset().active()


class QuoteLineQuerySet(CRMQuerySet):
    def update(self, **kwargs):
        raise CRMImmutableError('报价行禁止 QuerySet.update')

    def bulk_update(self, objs, fields, batch_size=None):
        raise CRMImmutableError('报价行禁止 bulk_update')

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False,
                    update_conflicts=False, update_fields=None, unique_fields=None):
        raise CRMImmutableError('报价行禁止 bulk_create，请逐行保存以同步报价汇总')


class QuoteLineManager(models.Manager.from_queryset(QuoteLineQuerySet)):
    pass


class QuoteLineActiveManager(QuoteLineManager):
    def get_queryset(self):
        return super().get_queryset().active()


class CRMAppendOnlyModel(models.Model):
    objects = CRMAppendOnlyManager()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise CRMImmutableError('追加写模型禁止修改')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise CRMImmutableError('追加写模型禁止删除')

    class Meta:
        abstract = True


class CRMFrozenFieldsModel(models.Model):
    frozen_fields = frozenset()

    def _assert_frozen_fields_unchanged(self, *, using=None):
        if self._state.adding:
            return
        database = using or self._state.db
        original = type(self)._base_manager.using(database).values(
            *self.frozen_fields
        ).get(pk=self.pk)
        if any(original[field] != getattr(self, field) for field in self.frozen_fields):
            raise CRMImmutableError('对象身份字段不可修改')

    def save(self, *args, **kwargs):
        self._assert_frozen_fields_unchanged(using=kwargs.get('using'))
        return super().save(*args, **kwargs)

    class Meta:
        abstract = True


class CRMSoftDeleteModel(models.Model):
    deleted_at = models.DateTimeField(
        null=True, blank=True, db_index=True, verbose_name='删除时间'
    )
    objects = CRMManager()
    active = CRMActiveManager()

    def soft_delete(self, *, using=None):
        if self.deleted_at is None:
            self.deleted_at = timezone.now()
            self.save(using=using, update_fields=['deleted_at'])
        return self

    def restore(self, *, using=None):
        if self.deleted_at is not None:
            original_deleted_at = self.deleted_at
            self.deleted_at = None
            database = using or router.db_for_write(type(self), instance=self)
            try:
                with transaction.atomic(using=database):
                    self.save(using=database, update_fields=['deleted_at'])
            except IntegrityError as exc:
                self.deleted_at = original_deleted_at
                raise SoftDeleteConflictError('恢复记录会与活动关系冲突') from exc
        return self

    @property
    def is_deleted(self):
        return self.deleted_at is not None

    class Meta:
        abstract = True


class CRMTimeStampedModel(CRMSoftDeleteModel):
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        abstract = True


class Lead(CRMTimeStampedModel):
    class Status(models.TextChoices):
        NEW = 'new', '新建'
        ASSIGNED = 'assigned', '已分配'
        CONTACTED = 'contacted', '已联系'
        NURTURING = 'nurturing', '培育中'
        QUALIFIED = 'qualified', '已确认'
        INVALID = 'invalid', '无效'
        CONVERTED = 'converted', '已转化'

    company_name = models.CharField(max_length=255, blank=True, default='', verbose_name='企业名称')
    contact_name = models.CharField(max_length=100, blank=True, default='', verbose_name='联系人姓名')
    position = models.CharField(max_length=100, blank=True, default='', verbose_name='职位')
    phone = models.CharField(max_length=50, blank=True, default='', verbose_name='联系电话')
    email = models.EmailField(blank=True, default='', verbose_name='电子邮箱')
    source = models.CharField(max_length=100, blank=True, default='', verbose_name='来源')
    source_detail = models.CharField(max_length=255, blank=True, default='', verbose_name='来源详情')
    industry = models.CharField(max_length=100, blank=True, default='', verbose_name='行业')
    company_size = models.CharField(max_length=50, blank=True, default='', verbose_name='企业规模')
    product_interest = models.CharField(max_length=255, blank=True, default='', verbose_name='意向产品')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW, verbose_name='状态')
    score = models.PositiveSmallIntegerField(default=0, verbose_name='评分')
    score_reasons = models.JSONField(default=dict, blank=True, verbose_name='评分原因')
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_leads', verbose_name='负责人'
    )
    department = models.ForeignKey(
        'department.Department', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_leads', verbose_name='所属部门'
    )
    first_response_at = models.DateTimeField(null=True, blank=True, verbose_name='首次响应时间')
    last_activity_at = models.DateTimeField(null=True, blank=True, verbose_name='最后活动时间')
    next_follow_at = models.DateTimeField(null=True, blank=True, verbose_name='下次跟进时间')
    invalid_reason = models.CharField(max_length=255, blank=True, default='', verbose_name='无效原因')
    converted_at = models.DateTimeField(null=True, blank=True, verbose_name='转化时间')
    converted_customer = models.ForeignKey(
        'customer.Customer', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_converted_leads', verbose_name='转化客户'
    )
    converted_contact = models.ForeignKey(
        'customer.Contact', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_converted_leads', verbose_name='转化联系人'
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_created_leads', verbose_name='创建人'
    )
    objects = LeadManager()
    active = LeadActiveManager()

    def clean(self):
        super().clean()
        if self.converted_customer_id and self.converted_contact_id:
            contact_customer_id = getattr(self.converted_contact, 'customer_id', None)
            if contact_customer_id != self.converted_customer_id:
                raise ValidationError({'converted_contact': '转化联系人必须属于转化客户'})
        if bool(self.converted_customer_id) != bool(self.converted_contact_id):
            raise ValidationError('转化客户与转化联系人必须同时填写或同时为空')

    def save(self, *args, **kwargs):
        self.full_clean(validate_constraints=False)
        return super().save(*args, **kwargs)

    class Meta:
        db_table = 'crm_lead'
        verbose_name = '销售线索'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['status', 'owner', 'next_follow_at'], name='crm_lead_follow_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (~models.Q(company_name=''))
                    | (~models.Q(contact_name=''))
                    | (~models.Q(phone=''))
                    | (~models.Q(email=''))
                ),
                name='crm_lead_identity_required',
            ),
            models.CheckConstraint(
                condition=models.Q(score__gte=0) & models.Q(score__lte=100),
                name='crm_lead_score_range',
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status='converted')
                    | (
                        models.Q(converted_at__isnull=False)
                        & models.Q(converted_customer__isnull=False)
                        & models.Q(converted_contact__isnull=False)
                    )
                ),
                name='crm_lead_converted_targets_required',
            ),
            models.CheckConstraint(
                condition=models.Q(status='converted') | models.Q(converted_at__isnull=True),
                name='crm_lead_unconverted_at_null',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(converted_customer__isnull=True, converted_contact__isnull=True)
                    | models.Q(converted_customer__isnull=False, converted_contact__isnull=False)
                ),
                name='crm_lead_conversion_refs_paired',
            ),
        ]


class SalesPipeline(CRMTimeStampedModel):
    code = models.CharField(max_length=50, unique=True, verbose_name='流程编码')
    name = models.CharField(max_length=100, verbose_name='流程名称')
    is_default = models.BooleanField(default=False, verbose_name='是否默认')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    sort_order = models.PositiveIntegerField(default=0, verbose_name='排序')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_created_pipelines', verbose_name='创建人'
    )

    class Meta:
        db_table = 'crm_sales_pipeline'
        verbose_name = '销售流程'
        verbose_name_plural = verbose_name
        ordering = ['sort_order', 'id']


class OpportunityStage(CRMTimeStampedModel):
    class StageType(models.TextChoices):
        OPEN = 'open', '进行中'
        WON = 'won', '赢单'
        LOST = 'lost', '输单'

    pipeline = models.ForeignKey(
        'crm.SalesPipeline', on_delete=models.CASCADE, related_name='stages', verbose_name='销售流程'
    )
    code = models.CharField(max_length=50, verbose_name='阶段编码')
    name = models.CharField(max_length=100, verbose_name='阶段名称')
    sort_order = models.PositiveIntegerField(default=0, verbose_name='排序')
    probability = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='赢单概率')
    stage_type = models.CharField(max_length=10, choices=StageType.choices, default=StageType.OPEN, verbose_name='阶段类型')
    entry_requirements = models.JSONField(default=dict, blank=True, verbose_name='进入要求')
    sla_days = models.PositiveIntegerField(default=0, verbose_name='SLA天数')

    class Meta:
        db_table = 'crm_opportunity_stage'
        verbose_name = '商机阶段'
        verbose_name_plural = verbose_name
        ordering = ['pipeline_id', 'sort_order', 'id']
        constraints = [
            models.UniqueConstraint(fields=['pipeline', 'code'], name='crm_stage_pipeline_code_uniq'),
            models.UniqueConstraint(fields=['pipeline', 'sort_order'], name='crm_stage_pipeline_order_uniq'),
            models.CheckConstraint(
                condition=models.Q(probability__gte=0) & models.Q(probability__lte=100),
                name='crm_stage_probability_range',
            ),
        ]


class Opportunity(CRMTimeStampedModel):
    class ForecastCategory(models.TextChoices):
        PIPELINE = 'pipeline', '管道'
        BEST_CASE = 'best_case', '最佳情况'
        COMMIT = 'commit', '承诺'
        CLOSED = 'closed', '已关闭'

    customer = models.ForeignKey('customer.Customer', on_delete=models.PROTECT, related_name='crm_opportunities', verbose_name='客户')
    primary_contact = models.ForeignKey('customer.Contact', on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_opportunities', verbose_name='主要联系人')
    source_lead = models.ForeignKey('crm.Lead', on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_opportunities', verbose_name='来源线索')
    pipeline = models.ForeignKey('crm.SalesPipeline', on_delete=models.PROTECT, related_name='opportunities', verbose_name='销售流程')
    stage = models.ForeignKey('crm.OpportunityStage', on_delete=models.PROTECT, related_name='opportunities', verbose_name='商机阶段')
    name = models.CharField(max_length=255, verbose_name='商机名称')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_opportunities', verbose_name='负责人')
    department = models.ForeignKey('department.Department', on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_opportunities', verbose_name='所属部门')
    amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='金额')
    currency = models.CharField(max_length=3, default='CNY', verbose_name='币种')
    probability = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='赢单概率')
    forecast_category = models.CharField(max_length=20, choices=ForecastCategory.choices, default=ForecastCategory.PIPELINE, verbose_name='预测分类')
    expected_close_date = models.DateField(null=True, blank=True, verbose_name='预计成交日期')
    description = models.TextField(blank=True, default='', verbose_name='商机描述')
    decision_criteria = models.TextField(blank=True, default='', verbose_name='决策标准')
    procurement_process = models.TextField(blank=True, default='', verbose_name='采购流程')
    risk_summary = models.TextField(blank=True, default='', verbose_name='风险摘要')
    won_reason = models.CharField(max_length=255, blank=True, default='', verbose_name='赢单原因')
    lost_reason = models.CharField(max_length=255, blank=True, default='', verbose_name='输单原因')
    stage_entered_at = models.DateTimeField(null=True, blank=True, verbose_name='进入阶段时间')
    closed_at = models.DateTimeField(null=True, blank=True, verbose_name='关闭时间')
    version = models.PositiveIntegerField(default=1, verbose_name='版本')
    objects = OpportunityManager()
    active = OpportunityActiveManager()
    direct_save_protected_fields = frozenset({
        'customer_id', 'primary_contact_id', 'source_lead_id', 'pipeline_id',
        'stage_id', 'name', 'owner_id', 'department_id', 'amount', 'currency',
        'probability', 'forecast_category', 'expected_close_date', 'description',
        'decision_criteria', 'procurement_process', 'risk_summary', 'won_reason',
        'lost_reason', 'stage_entered_at', 'closed_at', 'version',
    })

    def clean(self):
        super().clean()
        errors = {}
        stage = None
        if self.stage_id:
            try:
                stage = self.stage
            except ObjectDoesNotExist:
                stage = None
        if stage and self.pipeline_id and stage.pipeline_id != self.pipeline_id:
            errors['stage'] = '商机阶段必须属于所选销售流程'

        if self.primary_contact_id:
            try:
                contact_customer_id = self.primary_contact.customer_id
            except ObjectDoesNotExist:
                contact_customer_id = None
            if contact_customer_id != self.customer_id:
                errors['primary_contact'] = '主要联系人必须属于商机客户'

        if self.source_lead_id:
            try:
                source_customer_id = self.source_lead.converted_customer_id
            except ObjectDoesNotExist:
                source_customer_id = None
            if source_customer_id and source_customer_id != self.customer_id:
                errors['source_lead'] = '来源线索的转化客户必须与商机客户一致'

        if stage:
            is_closed = self.forecast_category == self.ForecastCategory.CLOSED
            if stage.stage_type == OpportunityStage.StageType.OPEN:
                if is_closed or self.closed_at or self.won_reason or self.lost_reason:
                    errors['stage'] = '进行中商机不能包含关闭时间或赢输单原因'
            elif stage.stage_type == OpportunityStage.StageType.WON:
                if not is_closed or not self.closed_at or not self.won_reason or self.lost_reason:
                    errors['stage'] = '赢单商机必须关闭且只填写赢单原因'
            elif stage.stage_type == OpportunityStage.StageType.LOST:
                if not is_closed or not self.closed_at or not self.lost_reason or self.won_reason:
                    errors['stage'] = '输单商机必须关闭且只填写输单原因'
        if errors:
            raise ValidationError(errors)

    def _assert_business_fields_unchanged(self, *, using=None, update_fields=None):
        if self._state.adding:
            return
        if update_fields is not None:
            attempted = set(update_fields)
            protected_names = {
                field.name
                for field in self._meta.concrete_fields
                if field.attname in self.direct_save_protected_fields
            }
            if attempted.intersection(protected_names | self.direct_save_protected_fields):
                raise CRMImmutableError('商机业务字段必须通过 optimistic_update 更新')
            return
        database = using or self._state.db
        original = type(self)._base_manager.using(database).values(
            *self.direct_save_protected_fields
        ).get(pk=self.pk)
        if any(getattr(self, field) != value for field, value in original.items()):
            raise CRMImmutableError('商机业务字段必须通过 optimistic_update 更新')

    @classmethod
    def _lock_for_product_amounts(cls, opportunity_ids, *, using):
        return list(
            cls.objects.using(using).select_for_update()
            .filter(pk__in=set(opportunity_ids)).order_by('pk')
        )

    @classmethod
    def _sync_locked_product_amounts(cls, opportunity_ids, *, using):
        for opportunity_id in sorted(set(opportunity_ids)):
            amount = OpportunityProduct.objects.using(using).filter(
                opportunity_id=opportunity_id, deleted_at__isnull=True
            ).aggregate(total=Sum('line_total'))['total'] or Decimal('0.00')
            opportunity = cls.objects.using(using).get(pk=opportunity_id)
            cls.objects.using(using).optimistic_update(
                opportunity_id, opportunity.version, amount=_money(amount)
            )

    def save(self, *args, **kwargs):
        self._assert_business_fields_unchanged(
            using=kwargs.get('using'), update_fields=kwargs.get('update_fields')
        )
        self.full_clean(validate_constraints=False)
        return super().save(*args, **kwargs)

    def optimistic_update(self, expected_version, **changes):
        next_version = type(self).objects.optimistic_update(
            self.pk, expected_version, **changes
        )
        for name, value in changes.items():
            setattr(self, name, value)
        self.version = next_version
        self.updated_at = timezone.now()
        return self

    class Meta:
        db_table = 'crm_opportunity'
        verbose_name = '销售商机'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['expected_close_date'], name='crm_opp_close_idx'),
            models.Index(fields=['forecast_category'], name='crm_opp_forecast_idx'),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gte=0), name='crm_opp_amount_nonnegative'),
            models.CheckConstraint(condition=models.Q(probability__gte=0) & models.Q(probability__lte=100), name='crm_opp_probability_range'),
            models.CheckConstraint(condition=models.Q(version__gte=1), name='crm_opp_version_positive'),
            models.CheckConstraint(
                condition=(
                    models.Q(forecast_category='closed', closed_at__isnull=False)
                    | (~models.Q(forecast_category='closed') & models.Q(closed_at__isnull=True))
                ),
                name='crm_opp_closed_at_consistent',
            ),
            models.CheckConstraint(
                condition=(
                    (
                        models.Q(forecast_category='closed')
                        & (
                            (models.Q(won_reason='') & ~models.Q(lost_reason=''))
                            | (~models.Q(won_reason='') & models.Q(lost_reason=''))
                        )
                    )
                    | (
                        ~models.Q(forecast_category='closed')
                        & models.Q(won_reason='', lost_reason='')
                    )
                ),
                name='crm_opp_close_reason_consistent',
            ),
        ]


class CustomerTeamMember(CRMSoftDeleteModel):
    ROLE_CHOICES = (
        ('owner', '负责人'), ('sales', '销售'), ('presales', '售前'),
        ('success', '客户成功'), ('observer', '观察者'),
    )

    customer = models.ForeignKey('customer.Customer', on_delete=models.CASCADE, related_name='crm_team_members', verbose_name='客户')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='crm_customer_team_members', verbose_name='用户')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='sales', verbose_name='角色')
    can_edit = models.BooleanField(default=False, verbose_name='可编辑')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'crm_customer_team_member'
        verbose_name = '客户团队成员'
        verbose_name_plural = verbose_name
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(
                fields=['customer', 'user'],
                condition=models.Q(deleted_at__isnull=True),
                name='crm_customer_user_active_uniq',
            ),
        ]


class OpportunityStageHistory(CRMAppendOnlyModel):
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.PROTECT, related_name='stage_history', verbose_name='商机')
    from_stage = models.ForeignKey('crm.OpportunityStage', on_delete=models.PROTECT, null=True, blank=True, related_name='history_from', verbose_name='原阶段')
    to_stage = models.ForeignKey('crm.OpportunityStage', on_delete=models.PROTECT, related_name='history_to', verbose_name='目标阶段')
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_stage_changes', verbose_name='变更人')
    changed_at = models.DateTimeField(auto_now_add=True, verbose_name='变更时间')
    duration_seconds = models.PositiveBigIntegerField(default=0, verbose_name='阶段持续秒数')
    amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='金额快照')
    probability = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='概率快照')
    expected_close_date = models.DateField(null=True, blank=True, verbose_name='预计成交日期快照')
    reason = models.CharField(max_length=255, blank=True, default='', verbose_name='变更原因')

    class Meta:
        db_table = 'crm_opportunity_stage_history'
        verbose_name = '商机阶段历史'
        verbose_name_plural = verbose_name
        ordering = ['-changed_at', '-id']
        constraints = [
            models.CheckConstraint(condition=models.Q(duration_seconds__gte=0), name='crm_stage_history_duration_nonnegative'),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name='crm_stage_history_amount_nonnegative'),
            models.CheckConstraint(condition=models.Q(probability__gte=0) & models.Q(probability__lte=100), name='crm_stage_history_probability_range'),
        ]


class OpportunityProduct(CRMSoftDeleteModel):
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.CASCADE, related_name='products', verbose_name='商机')
    product = models.ForeignKey('contract.Product', on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_opportunity_products', verbose_name='产品')
    product_name = models.CharField(max_length=255, default='', verbose_name='产品名称快照')
    product_code = models.CharField(max_length=100, blank=True, default='', verbose_name='产品编码快照')
    spec = models.CharField(max_length=255, blank=True, default='', verbose_name='产品规格快照')
    unit = models.CharField(max_length=50, blank=True, default='', verbose_name='单位快照')
    quantity = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('1.00'), verbose_name='数量')
    list_price = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='目录价')
    unit_price = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='成交单价')
    cost_price = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='成本价')
    discount_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='折扣率')
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='税率')
    line_total = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='行总额')
    sort_order = models.PositiveIntegerField(default=0, verbose_name='排序')
    objects = OpportunityProductManager()
    active = OpportunityProductActiveManager()

    @property
    def calculated_line_total(self):
        value = self.quantity * self.unit_price * (Decimal('1') - self.discount_rate / Decimal('100'))
        return _money(value * (Decimal('1') + self.tax_rate / Decimal('100')))

    def save(self, *args, **kwargs):
        database = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        old_opportunity_id = None
        if not self._state.adding:
            old_opportunity_id = type(self)._base_manager.using(database).filter(
                pk=self.pk
            ).values_list('opportunity_id', flat=True).first()
        self.line_total = self.calculated_line_total
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            kwargs['update_fields'] = set(update_fields) | {'line_total'}
            if old_opportunity_id and old_opportunity_id != self.opportunity_id:
                kwargs['update_fields'].add('opportunity')
        opportunity_ids = {
            opportunity_id
            for opportunity_id in (old_opportunity_id, self.opportunity_id)
            if opportunity_id
        }
        with transaction.atomic(using=database):
            Opportunity._lock_for_product_amounts(opportunity_ids, using=database)
            result = super().save(*args, **kwargs)
            Opportunity._sync_locked_product_amounts(opportunity_ids, using=database)
        return result

    def delete(self, *args, **kwargs):
        database = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        opportunity_id = self.opportunity_id
        with transaction.atomic(using=database):
            Opportunity._lock_for_product_amounts({opportunity_id}, using=database)
            result = super().delete(*args, **kwargs)
            Opportunity._sync_locked_product_amounts({opportunity_id}, using=database)
        return result

    class Meta:
        db_table = 'crm_opportunity_product'
        verbose_name = '商机产品'
        verbose_name_plural = verbose_name
        ordering = ['sort_order', 'id']
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='crm_opp_product_quantity_positive'),
            models.CheckConstraint(condition=models.Q(list_price__gte=0) & models.Q(unit_price__gte=0) & models.Q(cost_price__gte=0) & models.Q(line_total__gte=0), name='crm_opp_product_money_nonnegative'),
            models.CheckConstraint(condition=models.Q(discount_rate__gte=0) & models.Q(discount_rate__lte=100), name='crm_opp_product_discount_range'),
            models.CheckConstraint(condition=models.Q(tax_rate__gte=0) & models.Q(tax_rate__lte=100), name='crm_opp_product_tax_range'),
        ]


class Competitor(CRMTimeStampedModel):
    name = models.CharField(max_length=255, unique=True, verbose_name='竞争对手名称')
    website = models.URLField(max_length=500, blank=True, default='', verbose_name='网站')
    strengths = models.TextField(blank=True, default='', verbose_name='优势')
    weaknesses = models.TextField(blank=True, default='', verbose_name='劣势')
    is_active = models.BooleanField(default=True, verbose_name='是否有效')

    class Meta:
        db_table = 'crm_competitor'
        verbose_name = '竞争对手'
        verbose_name_plural = verbose_name
        ordering = ['name', 'id']


class OpportunityCompetitor(CRMSoftDeleteModel):
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.CASCADE, related_name='competitors', verbose_name='商机')
    competitor = models.ForeignKey('crm.Competitor', on_delete=models.CASCADE, related_name='opportunities', verbose_name='竞争对手')
    status = models.CharField(max_length=50, blank=True, default='', verbose_name='状态')
    notes = models.TextField(blank=True, default='', verbose_name='备注')
    influence = models.CharField(max_length=50, blank=True, default='', verbose_name='影响程度')

    class Meta:
        db_table = 'crm_opportunity_competitor'
        verbose_name = '商机竞争对手'
        verbose_name_plural = verbose_name
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(
                fields=['opportunity', 'competitor'],
                condition=models.Q(deleted_at__isnull=True),
                name='crm_opp_competitor_active_uniq',
            )
        ]


class SalesActivity(CRMSoftDeleteModel):
    ACTIVITY_TYPES = (
        ('phone', '电话'), ('email', '邮件'), ('meeting', '会议'),
        ('visit', '拜访'), ('chat', '聊天'), ('note', '备注'),
    )
    activity_type = models.CharField(max_length=20, choices=ACTIVITY_TYPES, verbose_name='活动类型')
    subject = models.CharField(max_length=255, verbose_name='主题')
    content = models.TextField(blank=True, default='', verbose_name='内容')
    direction = models.CharField(max_length=20, blank=True, default='', verbose_name='方向')
    status = models.CharField(max_length=50, blank=True, default='', verbose_name='状态')
    outcome = models.TextField(blank=True, default='', verbose_name='结果')
    occurred_at = models.DateTimeField(verbose_name='发生时间')
    duration_minutes = models.PositiveIntegerField(default=0, verbose_name='时长分钟')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_activities', verbose_name='负责人')
    lead = models.ForeignKey('crm.Lead', on_delete=models.CASCADE, null=True, blank=True, related_name='activities', verbose_name='线索')
    customer = models.ForeignKey('customer.Customer', on_delete=models.CASCADE, null=True, blank=True, related_name='crm_activities', verbose_name='客户')
    contact = models.ForeignKey('customer.Contact', on_delete=models.CASCADE, null=True, blank=True, related_name='crm_activities', verbose_name='联系人')
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.CASCADE, null=True, blank=True, related_name='activities', verbose_name='商机')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_created_activities', verbose_name='创建人')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'crm_sales_activity'
        verbose_name = '销售活动'
        verbose_name_plural = verbose_name
        ordering = ['-occurred_at', '-id']
        constraints = [
            models.CheckConstraint(condition=models.Q(duration_minutes__gte=0), name='crm_activity_duration_nonnegative'),
            models.CheckConstraint(condition=(~models.Q(lead=None) | ~models.Q(customer=None) | ~models.Q(contact=None) | ~models.Q(opportunity=None)), name='crm_activity_object_required'),
        ]


class MobileActivityEvidence(CRMFrozenFieldsModel):
    """Evidence collected on a mobile device for a sales activity.

    Source-side facts are frozen after creation.  Human transcript confirmation
    is intentionally represented separately so ASR output remains reviewable.
    """

    EVIDENCE_TYPES = (
        ('checkin', '拜访签到'),
        ('voice_transcript', '语音转写'),
    )
    activity = models.ForeignKey(
        'crm.SalesActivity', on_delete=models.CASCADE,
        related_name='mobile_evidence', verbose_name='销售活动',
    )
    evidence_type = models.CharField(max_length=30, choices=EVIDENCE_TYPES, verbose_name='证据类型')
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, verbose_name='纬度')
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, verbose_name='经度')
    accuracy_meters = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True, verbose_name='定位精度(米)')
    address = models.CharField(max_length=500, blank=True, default='', verbose_name='地址')
    device_recorded_at = models.DateTimeField(null=True, blank=True, verbose_name='设备记录时间')
    provider = models.CharField(max_length=100, blank=True, default='', verbose_name='证据提供方')
    provider_reference = models.CharField(max_length=255, blank=True, default='', verbose_name='提供方记录ID')
    raw_transcript = models.TextField(blank=True, default='', verbose_name='原始转写')
    confidence = models.DecimalField(max_digits=4, decimal_places=3, null=True, blank=True, verbose_name='转写置信度')
    confirmed_transcript = models.TextField(blank=True, default='', verbose_name='人工确认转写')
    is_human_confirmed = models.BooleanField(default=False, verbose_name='已人工确认')
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_confirmed_mobile_evidence', verbose_name='确认人',
    )
    confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name='确认时间')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_mobile_activity_evidence', verbose_name='创建人',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    frozen_fields = frozenset({
        'activity_id', 'evidence_type', 'latitude', 'longitude', 'accuracy_meters',
        'address', 'device_recorded_at', 'provider', 'provider_reference',
        'raw_transcript', 'confidence', 'created_by_id',
    })

    class Meta:
        db_table = 'crm_mobile_activity_evidence'
        verbose_name = '移动销售活动证据'
        verbose_name_plural = verbose_name
        ordering = ['created_at', 'id']
        indexes = [
            models.Index(fields=['activity', 'evidence_type'], name='crm_mobile_evidence_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(latitude__isnull=True) | (models.Q(latitude__gte=-90) & models.Q(latitude__lte=90))),
                name='crm_mobile_evidence_latitude_range',
            ),
            models.CheckConstraint(
                condition=(models.Q(longitude__isnull=True) | (models.Q(longitude__gte=-180) & models.Q(longitude__lte=180))),
                name='crm_mobile_evidence_longitude_range',
            ),
            models.CheckConstraint(
                condition=models.Q(accuracy_meters__isnull=True) | models.Q(accuracy_meters__gte=0),
                name='crm_mobile_evidence_accuracy_nonnegative',
            ),
            models.CheckConstraint(
                condition=models.Q(confidence__isnull=True) | (models.Q(confidence__gte=0) & models.Q(confidence__lte=1)),
                name='crm_mobile_evidence_confidence_range',
            ),
        ]


class SalesTask(CRMSoftDeleteModel):
    STATUS_CHOICES = (
        ('pending', '待处理'), ('in_progress', '进行中'), ('completed', '已完成'), ('cancelled', '已取消'),
    )
    PRIORITY_CHOICES = (('low', '低'), ('normal', '普通'), ('high', '高'), ('urgent', '紧急'))
    title = models.CharField(max_length=255, verbose_name='任务标题')
    description = models.TextField(blank=True, default='', verbose_name='任务描述')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='normal', verbose_name='优先级')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_tasks', verbose_name='负责人')
    due_at = models.DateTimeField(null=True, blank=True, verbose_name='截止时间')
    remind_at = models.DateTimeField(null=True, blank=True, verbose_name='提醒时间')
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name='完成时间')
    result = models.TextField(blank=True, default='', verbose_name='结果')
    recurrence_rule = models.JSONField(default=dict, blank=True, verbose_name='重复规则')
    lead = models.ForeignKey('crm.Lead', on_delete=models.CASCADE, null=True, blank=True, related_name='tasks', verbose_name='线索')
    customer = models.ForeignKey('customer.Customer', on_delete=models.CASCADE, null=True, blank=True, related_name='crm_tasks', verbose_name='客户')
    contact = models.ForeignKey('customer.Contact', on_delete=models.CASCADE, null=True, blank=True, related_name='crm_tasks', verbose_name='联系人')
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.CASCADE, null=True, blank=True, related_name='tasks', verbose_name='商机')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_created_tasks', verbose_name='创建人')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'crm_sales_task'
        verbose_name = '销售任务'
        verbose_name_plural = verbose_name
        ordering = ['due_at', 'id']
        indexes = [models.Index(fields=['owner', 'status', 'due_at'], name='crm_task_owner_status_idx')]
        constraints = [
            models.CheckConstraint(condition=(~models.Q(lead=None) | ~models.Q(customer=None) | ~models.Q(contact=None) | ~models.Q(opportunity=None)), name='crm_task_object_required'),
        ]


class Quote(CRMTimeStampedModel):
    STATUS_CHOICES = (
        ('draft', '草稿'), ('submitted', '已提交'), ('approved', '已审批'), ('rejected', '已驳回'),
        ('sent', '已发送'), ('accepted', '已接受'), ('expired', '已过期'), ('cancelled', '已取消'),
    )
    quote_number = models.CharField(max_length=100, unique=True, verbose_name='报价单号')
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.PROTECT, related_name='quotes', verbose_name='商机')
    customer = models.ForeignKey('customer.Customer', on_delete=models.PROTECT, related_name='crm_quotes', verbose_name='客户')
    version_no = models.PositiveIntegerField(default=1, verbose_name='版本号')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='状态')
    approval_status = models.CharField(max_length=20, default='pending', verbose_name='审批状态')
    currency = models.CharField(max_length=3, default='CNY', verbose_name='币种')
    subtotal = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='小计')
    discount_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='折扣金额')
    tax_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='税额')
    total_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='总金额')
    valid_until = models.DateField(null=True, blank=True, verbose_name='有效期至')
    terms = models.TextField(blank=True, default='', verbose_name='条款')
    notes = models.TextField(blank=True, default='', verbose_name='备注')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_created_quotes', verbose_name='创建人')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_approved_quotes', verbose_name='审批人')
    accepted_at = models.DateTimeField(null=True, blank=True, verbose_name='接受时间')
    objects = QuoteManager()
    active = QuoteActiveManager()

    @classmethod
    def _lock_for_totals(cls, quote_ids, *, using):
        return list(
            cls.objects.using(using).select_for_update()
            .filter(pk__in=set(quote_ids)).order_by('pk').values_list('pk', flat=True)
        )

    @classmethod
    def _sync_locked_totals(cls, quote_ids, *, using):
        for quote_id in set(quote_ids):
            totals = QuoteLine.objects.using(using).filter(
                quote_id=quote_id, deleted_at__isnull=True
            ).aggregate(
                subtotal=Sum('subtotal'),
                discount_amount=Sum('discount_amount'),
                tax_amount=Sum('tax_amount'),
                total_amount=Sum('line_total'),
            )
            values = {
                name: _money(value or Decimal('0.00'))
                for name, value in totals.items()
            }
            models.QuerySet.update(
                cls.objects.using(using).filter(pk=quote_id), **values
            )

    def save(self, *args, **kwargs):
        adding = self._state.adding
        if not adding:
            database = kwargs.get('using') or self._state.db or router.db_for_write(
                type(self), instance=self
            )
            original = type(self)._base_manager.using(database).values(
                'subtotal', 'discount_amount', 'tax_amount', 'total_amount'
            ).get(pk=self.pk)
            if any(getattr(self, field) != original[field] for field in original):
                raise CRMImmutableError('报价汇总金额只能由报价行同步')
        database = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=database):
            result = super().save(*args, **kwargs)
            Quote._lock_for_totals({self.pk}, using=database)
            Quote._sync_locked_totals({self.pk}, using=database)
        return result

    def _calculated_components(self):
        if not self.pk:
            return Decimal('0.00'), Decimal('0.00'), Decimal('0.00')
        subtotal = Decimal('0.00')
        discount = Decimal('0.00')
        tax = Decimal('0.00')
        for line in self.lines.filter(deleted_at__isnull=True):
            subtotal += line.calculated_subtotal
            discount += line.calculated_discount
            tax += line.calculated_tax
        return _money(subtotal), _money(discount), _money(tax)

    @property
    def calculated_subtotal(self):
        return self._calculated_components()[0]

    @property
    def calculated_discount(self):
        return self._calculated_components()[1]

    @property
    def calculated_tax(self):
        return self._calculated_components()[2]

    @property
    def calculated_total(self):
        subtotal, discount, tax = self._calculated_components()
        return _nonnegative_money(subtotal - discount + tax)

    class Meta:
        db_table = 'crm_quote'
        verbose_name = '报价单'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        constraints = [
            models.CheckConstraint(condition=models.Q(version_no__gte=1), name='crm_quote_version_positive'),
            models.CheckConstraint(condition=models.Q(subtotal__gte=0) & models.Q(discount_amount__gte=0) & models.Q(tax_amount__gte=0) & models.Q(total_amount__gte=0), name='crm_quote_money_nonnegative'),
        ]


class QuoteLine(CRMSoftDeleteModel):
    quote = models.ForeignKey('crm.Quote', on_delete=models.CASCADE, related_name='lines', verbose_name='报价单')
    line_no = models.PositiveIntegerField(verbose_name='行号')
    product = models.ForeignKey('contract.Product', on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_quote_lines', verbose_name='产品')
    product_name = models.CharField(max_length=255, default='', verbose_name='产品名称快照')
    product_code = models.CharField(max_length=100, blank=True, default='', verbose_name='产品编码快照')
    spec = models.CharField(max_length=255, blank=True, default='', verbose_name='产品规格快照')
    unit = models.CharField(max_length=50, blank=True, default='', verbose_name='单位快照')
    quantity = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('1.00'), verbose_name='数量')
    unit_price = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='成交单价')
    list_price = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='目录价')
    cost_price = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='成本价')
    subtotal = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='小计')
    discount_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='折扣金额')
    tax_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='税额')
    discount_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='折扣率')
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='税率')
    line_total = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='行总额')
    objects = QuoteLineManager()
    active = QuoteLineActiveManager()

    @property
    def calculated_subtotal(self):
        return _money(self.quantity * self.unit_price)

    @property
    def calculated_discount(self):
        return _money(self.calculated_subtotal * self.discount_rate / Decimal('100'))

    @property
    def calculated_tax(self):
        taxable_amount = self.calculated_subtotal - self.calculated_discount
        return _money(taxable_amount * self.tax_rate / Decimal('100'))

    @property
    def calculated_total(self):
        return _nonnegative_money(
            self.calculated_subtotal - self.calculated_discount + self.calculated_tax
        )

    @property
    def calculated_discount_amount(self):
        return self.calculated_discount

    @property
    def calculated_tax_amount(self):
        return self.calculated_tax

    @property
    def calculated_line_total(self):
        return self.calculated_total

    def save(self, *args, **kwargs):
        database = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        if self.quote_id:
            quote_status = Quote.objects.using(database).filter(pk=self.quote_id).values_list(
                'status', flat=True
            ).first()
            if quote_status and quote_status != 'draft':
                raise CRMImmutableError('已提交报价不允许修改报价明细')
        old_quote_id = None
        if not self._state.adding:
            old_quote_id = type(self)._base_manager.using(database).filter(
                pk=self.pk
            ).values_list('quote_id', flat=True).first()
        self.subtotal = self.calculated_subtotal
        self.discount_amount = self.calculated_discount
        self.tax_amount = self.calculated_tax
        self.line_total = self.calculated_total
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            kwargs['update_fields'] = set(update_fields) | {
                'subtotal', 'discount_amount', 'tax_amount', 'line_total',
            }
            if old_quote_id and old_quote_id != self.quote_id:
                kwargs['update_fields'].add('quote')
        quote_ids = {quote_id for quote_id in (old_quote_id, self.quote_id) if quote_id}
        with transaction.atomic(using=database):
            Quote._lock_for_totals(quote_ids, using=database)
            result = super().save(*args, **kwargs)
            Quote._sync_locked_totals(quote_ids, using=database)
        return result

    def delete(self, *args, **kwargs):
        database = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        quote_id = self.quote_id
        quote_status = Quote.objects.using(database).filter(pk=quote_id).values_list(
            'status', flat=True
        ).first()
        if quote_status and quote_status != 'draft':
            raise CRMImmutableError('已提交报价不允许修改报价明细')
        with transaction.atomic(using=database):
            Quote._lock_for_totals({quote_id}, using=database)
            result = super().delete(*args, **kwargs)
            Quote._sync_locked_totals({quote_id}, using=database)
        return result

    class Meta:
        db_table = 'crm_quote_line'
        verbose_name = '报价单明细'
        verbose_name_plural = verbose_name
        ordering = ['line_no', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['quote', 'line_no'], condition=models.Q(deleted_at__isnull=True),
                name='crm_quote_line_no_active_uniq',
            ),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='crm_quote_line_quantity_positive'),
            models.CheckConstraint(condition=models.Q(unit_price__gte=0) & models.Q(list_price__gte=0) & models.Q(cost_price__gte=0) & models.Q(subtotal__gte=0) & models.Q(discount_amount__gte=0) & models.Q(tax_amount__gte=0) & models.Q(line_total__gte=0), name='crm_quote_line_money_nonnegative'),
            models.CheckConstraint(condition=models.Q(discount_rate__gte=0) & models.Q(discount_rate__lte=100), name='crm_quote_line_discount_range'),
            models.CheckConstraint(condition=models.Q(tax_rate__gte=0) & models.Q(tax_rate__lte=100), name='crm_quote_line_tax_range'),
        ]


class QuoteVersion(CRMAppendOnlyModel):
    quote = models.ForeignKey('crm.Quote', on_delete=models.PROTECT, related_name='versions', verbose_name='报价单')
    version_no = models.PositiveIntegerField(verbose_name='版本号')
    snapshot = models.JSONField(default=dict, verbose_name='快照')
    change_reason = models.CharField(max_length=255, blank=True, default='', verbose_name='变更原因')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_quote_versions', verbose_name='创建人')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'crm_quote_version'
        verbose_name = '报价单版本'
        verbose_name_plural = verbose_name
        ordering = ['-version_no', '-id']
        constraints = [
            models.UniqueConstraint(fields=['quote', 'version_no'], name='crm_quote_version_no_uniq'),
            models.CheckConstraint(condition=models.Q(version_no__gte=1), name='crm_quote_version_no_positive'),
        ]


class CRMEvent(CRMFrozenFieldsModel):
    STATUS_CHOICES = (
        ('pending', '待处理'), ('processing', '处理中'), ('completed', '已完成'),
        ('failed', '失败'), ('dead', '已放弃'),
    )
    event_type = models.CharField(max_length=100, verbose_name='事件类型')
    aggregate_type = models.CharField(max_length=100, verbose_name='聚合类型')
    aggregate_id = models.CharField(max_length=100, verbose_name='聚合ID')
    payload = models.JSONField(default=dict, verbose_name='事件载荷')
    idempotency_key = models.CharField(max_length=255, unique=True, verbose_name='幂等键')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    available_at = models.DateTimeField(default=timezone.now, verbose_name='可处理时间')
    attempts = models.PositiveIntegerField(default=0, verbose_name='尝试次数')
    locked_at = models.DateTimeField(null=True, blank=True, verbose_name='锁定时间')
    locked_by = models.CharField(max_length=100, blank=True, default='', verbose_name='锁定者')
    processed_at = models.DateTimeField(null=True, blank=True, verbose_name='处理时间')
    last_error = models.TextField(blank=True, default='', verbose_name='最后错误')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    frozen_fields = frozenset({
        'event_type', 'aggregate_type', 'aggregate_id', 'payload', 'idempotency_key',
    })
    objects = CRMEventManager()

    class Meta:
        db_table = 'crm_event'
        verbose_name = 'CRM事件'
        verbose_name_plural = verbose_name
        ordering = ['available_at', 'id']
        indexes = [
            models.Index(fields=['status', 'available_at'], name='crm_event_pending_idx'),
        ]
        constraints = [models.CheckConstraint(condition=models.Q(attempts__gte=0), name='crm_event_attempts_nonnegative')]


class AutomationRule(CRMTimeStampedModel):
    STATUS_CHOICES = (('draft', '草稿'), ('active', '启用'), ('inactive', '停用'))
    code = models.CharField(max_length=100, verbose_name='规则编码')
    name = models.CharField(max_length=255, verbose_name='规则名称')
    trigger_type = models.CharField(max_length=100, verbose_name='触发类型')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='状态')
    version = models.PositiveIntegerField(default=1, verbose_name='版本')
    conditions = models.JSONField(default=dict, verbose_name='条件')
    actions = models.JSONField(default=dict, verbose_name='动作')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_automation_rules', verbose_name='创建人')
    objects = AutomationRuleManager()
    immutable_fields = frozenset({
        'code', 'name', 'trigger_type', 'version', 'conditions', 'actions',
        'created_by_id',
    })

    def save(self, *args, **kwargs):
        allow_status_transition = kwargs.pop('_allow_status_transition', False)
        if not self._state.adding:
            database = kwargs.get('using') or self._state.db
            original = type(self)._base_manager.using(database).filter(pk=self.pk).values(
                'status', *self.immutable_fields
            ).first()
            if original and original['status'] != 'draft':
                if any(original[field] != getattr(self, field) for field in self.immutable_fields):
                    raise CRMImmutableError('已发布自动化规则版本不可修改')
                if original['status'] != self.status and not allow_status_transition:
                    raise CRMImmutableError('已发布自动化规则状态必须通过生命周期服务修改')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if not self._state.adding:
            status = type(self)._base_manager.filter(pk=self.pk).values_list(
                'status', flat=True
            ).first()
            if status and status != 'draft':
                raise CRMImmutableError('已发布自动化规则版本不可删除')
        return super().delete(*args, **kwargs)

    class Meta:
        db_table = 'crm_automation_rule'
        verbose_name = '自动化规则'
        verbose_name_plural = verbose_name
        ordering = ['code', 'id']
        constraints = [
            models.UniqueConstraint(fields=['code', 'version'], name='crm_automation_rule_code_version_uniq'),
            models.UniqueConstraint(
                fields=['code'], condition=models.Q(status='active'),
                name='crm_automation_rule_active_code_uniq',
            ),
            models.CheckConstraint(condition=models.Q(version__gte=1), name='crm_automation_rule_version_positive'),
        ]


class AutomationExecution(CRMFrozenFieldsModel):
    STATUS_CHOICES = (
        ('pending', '待处理'), ('running', '运行中'), ('completed', '已完成'),
        ('failed', '失败'), ('skipped', '已跳过'),
    )
    rule = models.ForeignKey('crm.AutomationRule', on_delete=models.PROTECT, related_name='executions', verbose_name='规则')
    event = models.ForeignKey('crm.CRMEvent', on_delete=models.PROTECT, related_name='automation_executions', verbose_name='事件')
    idempotency_key = models.CharField(max_length=255, unique=True, verbose_name='幂等键')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    input_snapshot = models.JSONField(default=dict, verbose_name='输入快照')
    result = models.JSONField(default=dict, verbose_name='执行结果')
    attempts = models.PositiveIntegerField(default=0, verbose_name='尝试次数')
    error = models.TextField(blank=True, default='', verbose_name='错误')
    started_at = models.DateTimeField(null=True, blank=True, verbose_name='开始时间')
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name='结束时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    frozen_fields = frozenset({
        'rule_id', 'event_id', 'idempotency_key', 'input_snapshot',
    })
    objects = AutomationExecutionManager()

    class Meta:
        db_table = 'crm_automation_execution'
        verbose_name = '自动化执行记录'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['rule', 'event'], name='crm_automation_rule_event_uniq'),
            models.CheckConstraint(condition=models.Q(attempts__gte=0), name='crm_automation_attempts_nonnegative'),
        ]


class CustomerHealthSnapshot(CRMAppendOnlyModel):
    LEVEL_CHOICES = (
        ('healthy', '健康'), ('attention', '需关注'),
        ('risk', '风险'), ('critical', '高风险'),
    )

    snapshot_date = models.DateField(verbose_name='快照日期')
    customer = models.ForeignKey(
        'customer.Customer', on_delete=models.PROTECT,
        related_name='crm_health_snapshots', verbose_name='客户',
    )
    score = models.PositiveSmallIntegerField(verbose_name='健康分')
    level = models.CharField(
        max_length=20, choices=LEVEL_CHOICES, verbose_name='健康等级'
    )
    factors = models.JSONField(default=dict, verbose_name='评分因素')
    facts = models.JSONField(default=dict, verbose_name='事实依据')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_health_snapshots', verbose_name='创建人',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'crm_customer_health_snapshot'
        verbose_name = '客户健康快照'
        verbose_name_plural = verbose_name
        ordering = ['-snapshot_date', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['snapshot_date', 'customer'],
                name='crm_health_date_customer_uniq',
            ),
            models.CheckConstraint(
                condition=models.Q(score__gte=0) & models.Q(score__lte=100),
                name='crm_health_score_range',
            ),
        ]


class RenewalPlan(CRMTimeStampedModel):
    STATUS_CHOICES = (
        ('upcoming', '待启动'), ('engaging', '续约沟通中'),
        ('quoted', '已报价'), ('renewed', '已续约'), ('lost', '未续约'),
    )

    customer = models.ForeignKey(
        'customer.Customer', on_delete=models.PROTECT,
        related_name='crm_renewal_plans', verbose_name='客户',
    )
    contract = models.ForeignKey(
        'customer.CustomerContract', on_delete=models.PROTECT,
        related_name='crm_renewal_plans', verbose_name='来源合同',
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_renewal_plans', verbose_name='负责人',
    )
    health_snapshot = models.ForeignKey(
        'crm.CustomerHealthSnapshot', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='renewal_plans', verbose_name='健康快照',
    )
    opportunity = models.ForeignKey(
        'crm.Opportunity', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='renewal_plans', verbose_name='续约商机',
    )
    task = models.OneToOneField(
        'crm.SalesTask', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='renewal_plan', verbose_name='续约任务',
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='upcoming', verbose_name='状态'
    )
    renewal_date = models.DateField(verbose_name='续约日期')
    target_amount = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='目标金额'
    )
    next_action = models.CharField(
        max_length=255, blank=True, default='', verbose_name='下一步行动'
    )
    source = models.CharField(
        max_length=50, default='contract_expiry', verbose_name='来源'
    )

    class Meta:
        db_table = 'crm_renewal_plan'
        verbose_name = '客户续约计划'
        verbose_name_plural = verbose_name
        ordering = ['renewal_date', 'id']
        indexes = [
            models.Index(fields=['status', 'renewal_date'], name='crm_renewal_status_date_idx'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['contract'], condition=models.Q(deleted_at__isnull=True),
                name='crm_renewal_contract_active_uniq',
            ),
            models.CheckConstraint(
                condition=models.Q(target_amount__gte=0),
                name='crm_renewal_amount_nonnegative',
            ),
        ]


class CustomerMergeRecord(CRMAppendOnlyModel):
    primary_customer = models.ForeignKey(
        'customer.Customer', on_delete=models.PROTECT,
        related_name='crm_merge_records_as_primary', verbose_name='主客户',
    )
    merged_customer = models.OneToOneField(
        'customer.Customer', on_delete=models.PROTECT,
        related_name='crm_merge_record_as_duplicate', verbose_name='被合并客户',
    )
    field_decisions = models.JSONField(default=dict, blank=True, verbose_name='字段决策')
    relation_counts = models.JSONField(default=dict, blank=True, verbose_name='关联迁移计数')
    merged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_customer_merges', verbose_name='合并人',
    )
    merged_at = models.DateTimeField(auto_now_add=True, verbose_name='合并时间')

    def clean(self):
        super().clean()
        if self.primary_customer_id and self.primary_customer_id == self.merged_customer_id:
            raise ValidationError({'merged_customer': '主客户与被合并客户不能相同'})

    def save(self, *args, **kwargs):
        self.full_clean(validate_constraints=False)
        return super().save(*args, **kwargs)

    class Meta:
        db_table = 'crm_customer_merge_record'
        verbose_name = '客户合并记录'
        verbose_name_plural = verbose_name
        ordering = ['-merged_at', '-id']


class DataExportAudit(CRMAppendOnlyModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_export_audits', verbose_name='导出人',
    )
    resource = models.CharField(max_length=100, verbose_name='资源类型')
    purpose = models.CharField(max_length=255, verbose_name='导出用途')
    filter_summary = models.JSONField(default=dict, blank=True, verbose_name='筛选摘要')
    row_count = models.PositiveIntegerField(default=0, verbose_name='导出行数')
    masked = models.BooleanField(default=True, verbose_name='是否脱敏')
    sensitivity = models.CharField(max_length=20, default='standard', verbose_name='敏感级别')
    request_id = models.CharField(max_length=100, blank=True, default='', verbose_name='请求标识')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'crm_data_export_audit'
        verbose_name = 'CRM数据导出审计'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['resource', 'created_at'], name='crm_export_resource_idx')]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(row_count__gte=0),
                name='crm_export_row_count_nonnegative',
            ),
        ]
        permissions = [
            ('export_sensitive_customer', '导出客户敏感字段'),
        ]


class MarketingCampaign(CRMTimeStampedModel):
    CHANNEL_CHOICES = (
        ('email', '邮件'), ('sms', '短信'), ('wecom', '企业微信'),
        ('webhook', 'Webhook'), ('phone', '电话'),
    )
    STATUS_CHOICES = (
        ('draft', '草稿'), ('active', '进行中'),
        ('paused', '已暂停'), ('completed', '已完成'),
    )

    name = models.CharField(max_length=255, verbose_name='活动名称')
    objective = models.CharField(max_length=255, blank=True, default='', verbose_name='活动目标')
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, verbose_name='渠道')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='状态')
    content_template = models.TextField(verbose_name='内容模板')
    audience_filter = models.JSONField(default=dict, blank=True, verbose_name='受众筛选')
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_marketing_campaigns', verbose_name='负责人',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_created_campaigns', verbose_name='创建人',
    )

    class Meta:
        db_table = 'crm_marketing_campaign'
        verbose_name = '营销活动'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']


class ContactChannelPreference(CRMAppendOnlyModel):
    STATUS_CHOICES = (
        ('opted_in', '已订阅'), ('opted_out', '已退订'), ('blocked', '已阻止'),
    )

    contact = models.ForeignKey(
        'customer.Contact', on_delete=models.PROTECT,
        related_name='crm_channel_preferences', verbose_name='联系人',
    )
    channel = models.CharField(
        max_length=20, choices=MarketingCampaign.CHANNEL_CHOICES, verbose_name='渠道'
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, verbose_name='状态')
    reason = models.CharField(max_length=255, blank=True, default='', verbose_name='原因')
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='crm_contact_preferences', verbose_name='操作人',
    )
    changed_at = models.DateTimeField(auto_now_add=True, verbose_name='变更时间')

    class Meta:
        db_table = 'crm_contact_channel_preference'
        verbose_name = '联系人渠道偏好'
        verbose_name_plural = verbose_name
        ordering = ['-changed_at', '-id']
        indexes = [
            models.Index(fields=['contact', 'channel', 'changed_at'], name='crm_contact_pref_idx'),
        ]


class CampaignMember(CRMTimeStampedModel):
    STATUS_CHOICES = (
        ('pending', '待处理'), ('suppressed', '已抑制'), ('queued', '待发送'),
        ('sent', '已发送'), ('delivered', '已送达'), ('failed', '失败'),
        ('responded', '已响应'),
    )

    campaign = models.ForeignKey(
        'crm.MarketingCampaign', on_delete=models.CASCADE,
        related_name='members', verbose_name='营销活动',
    )
    customer = models.ForeignKey(
        'customer.Customer', on_delete=models.PROTECT,
        related_name='crm_campaign_memberships', verbose_name='客户',
    )
    contact = models.ForeignKey(
        'customer.Contact', on_delete=models.PROTECT,
        related_name='crm_campaign_memberships', verbose_name='联系人',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    suppression_reason = models.CharField(max_length=255, blank=True, default='', verbose_name='抑制原因')
    provider_message_id = models.CharField(max_length=255, blank=True, default='', verbose_name='渠道消息ID')
    queued_at = models.DateTimeField(null=True, blank=True, verbose_name='排队时间')
    sent_at = models.DateTimeField(null=True, blank=True, verbose_name='发送时间')
    delivered_at = models.DateTimeField(null=True, blank=True, verbose_name='送达时间')
    last_error = models.TextField(blank=True, default='', verbose_name='最后错误')

    class Meta:
        db_table = 'crm_campaign_member'
        verbose_name = '营销活动成员'
        verbose_name_plural = verbose_name
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(
                fields=['campaign', 'contact'], condition=models.Q(deleted_at__isnull=True),
                name='crm_campaign_contact_active_uniq',
            ),
        ]


class PriceBook(CRMTimeStampedModel):
    name = models.CharField(max_length=255, verbose_name='价目表名称')
    currency = models.CharField(max_length=3, default='CNY', verbose_name='币种')
    segment = models.CharField(max_length=100, blank=True, default='', verbose_name='适用客户分层')
    valid_from = models.DateField(null=True, blank=True, verbose_name='生效日')
    valid_until = models.DateField(null=True, blank=True, verbose_name='失效日')
    is_active = models.BooleanField(default=True, verbose_name='启用')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_price_books', verbose_name='创建人')

    class Meta:
        db_table = 'crm_price_book'
        verbose_name = 'CPQ价目表'
        verbose_name_plural = verbose_name
        ordering = ['name', 'id']
        constraints = [models.CheckConstraint(condition=models.Q(valid_until__isnull=True) | models.Q(valid_from__isnull=True) | models.Q(valid_until__gte=models.F('valid_from')), name='crm_price_book_valid_range')]


class PriceBookEntry(CRMTimeStampedModel):
    price_book = models.ForeignKey('crm.PriceBook', on_delete=models.CASCADE, related_name='entries', verbose_name='价目表')
    product = models.ForeignKey('contract.Product', on_delete=models.PROTECT, related_name='crm_price_book_entries', verbose_name='产品')
    list_price = models.DecimalField(max_digits=15, decimal_places=2, verbose_name='目录价')
    floor_price = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='底价')
    max_discount_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='免审批最大折扣率')

    class Meta:
        db_table = 'crm_price_book_entry'
        verbose_name = 'CPQ价目表条目'
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(fields=['price_book', 'product'], condition=models.Q(deleted_at__isnull=True), name='crm_price_book_product_active_uniq'),
            models.CheckConstraint(condition=models.Q(list_price__gte=0) & models.Q(floor_price__gte=0) & models.Q(list_price__gte=models.F('floor_price')), name='crm_price_book_entry_price_range'),
            models.CheckConstraint(condition=models.Q(max_discount_rate__gte=0) & models.Q(max_discount_rate__lte=100), name='crm_price_book_entry_discount_range'),
        ]


class CPQApprovalPolicy(CRMTimeStampedModel):
    name = models.CharField(max_length=255, verbose_name='审批策略名称')
    min_discount_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='触发折扣率')
    min_margin_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='最低毛利率')
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_cpq_approval_policies', verbose_name='审批人')
    is_active = models.BooleanField(default=True, verbose_name='启用')

    class Meta:
        db_table = 'crm_cpq_approval_policy'
        verbose_name = 'CPQ审批策略'
        verbose_name_plural = verbose_name
        constraints = [models.CheckConstraint(condition=models.Q(min_discount_rate__gte=0) & models.Q(min_discount_rate__lte=100) & models.Q(min_margin_rate__gte=0) & models.Q(min_margin_rate__lte=100), name='crm_cpq_policy_rate_range')]


class CPQApproval(CRMTimeStampedModel):
    STATUS_CHOICES = (('pending', '待审批'), ('approved', '已批准'), ('rejected', '已拒绝'), ('cancelled', '已取消'))
    quote = models.ForeignKey('crm.Quote', on_delete=models.CASCADE, related_name='cpq_approvals', verbose_name='报价单')
    policy = models.ForeignKey('crm.CPQApprovalPolicy', on_delete=models.PROTECT, related_name='approvals', verbose_name='审批策略')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    reason = models.TextField(blank=True, default='', verbose_name='触发原因')
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_cpq_decisions', verbose_name='审批人')
    decided_at = models.DateTimeField(null=True, blank=True, verbose_name='审批时间')

    class Meta:
        db_table = 'crm_cpq_approval'
        verbose_name = 'CPQ报价审批'
        verbose_name_plural = verbose_name
        constraints = [models.UniqueConstraint(fields=['quote', 'policy'], condition=models.Q(deleted_at__isnull=True), name='crm_cpq_quote_policy_active_uniq')]


class SalesTerritory(CRMTimeStampedModel):
    name = models.CharField(max_length=255, verbose_name='区域名称')
    code = models.CharField(max_length=100, unique=True, verbose_name='区域编码')
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='children', verbose_name='上级区域')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_territories', verbose_name='区域负责人')
    rule = models.JSONField(default=dict, blank=True, verbose_name='分配规则')
    is_active = models.BooleanField(default=True, verbose_name='启用')

    class Meta:
        db_table = 'crm_sales_territory'
        verbose_name = '销售区域'
        verbose_name_plural = verbose_name
        ordering = ['code', 'id']


class SalesQuota(CRMTimeStampedModel):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='crm_quotas', verbose_name='销售人员')
    territory = models.ForeignKey('crm.SalesTerritory', on_delete=models.PROTECT, null=True, blank=True, related_name='quotas', verbose_name='销售区域')
    period_start = models.DateField(verbose_name='周期开始')
    period_end = models.DateField(verbose_name='周期结束')
    target_amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name='目标金额')
    attained_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='已达成金额')
    committed_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='承诺金额')

    class Meta:
        db_table = 'crm_sales_quota'
        verbose_name = '销售配额'
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(fields=['owner', 'territory', 'period_start', 'period_end'], condition=models.Q(deleted_at__isnull=True), name='crm_quota_active_period_uniq'),
            models.CheckConstraint(condition=models.Q(period_end__gte=models.F('period_start')), name='crm_quota_period_range'),
            models.CheckConstraint(condition=models.Q(target_amount__gte=0) & models.Q(attained_amount__gte=0) & models.Q(committed_amount__gte=0), name='crm_quota_amount_nonnegative'),
        ]


class PartnerAccount(CRMTimeStampedModel):
    PARTNER_TYPES = (('reseller', '经销商'), ('referral', '推荐伙伴'), ('implementation', '实施伙伴'), ('technology', '技术伙伴'))
    name = models.CharField(max_length=255, verbose_name='伙伴名称')
    partner_type = models.CharField(max_length=30, choices=PARTNER_TYPES, verbose_name='伙伴类型')
    tier = models.CharField(max_length=50, blank=True, default='', verbose_name='伙伴等级')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_partner_accounts', verbose_name='负责人')
    customer = models.ForeignKey('customer.Customer', on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_partner_accounts', verbose_name='关联客户')
    is_active = models.BooleanField(default=True, verbose_name='启用')

    class Meta:
        db_table = 'crm_partner_account'
        verbose_name = '合作伙伴'
        verbose_name_plural = verbose_name


class PartnerReferral(CRMTimeStampedModel):
    STATUS_CHOICES = (('registered', '已注册'), ('accepted', '已接受'), ('rejected', '已拒绝'), ('won', '已赢单'), ('lost', '已输单'))
    partner = models.ForeignKey('crm.PartnerAccount', on_delete=models.PROTECT, related_name='referrals', verbose_name='合作伙伴')
    customer = models.ForeignKey('customer.Customer', on_delete=models.PROTECT, related_name='crm_partner_referrals', verbose_name='客户')
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.SET_NULL, null=True, blank=True, related_name='partner_referrals', verbose_name='商机')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='registered', verbose_name='状态')
    referral_fee_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='分佣比例')
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_partner_referrals_registered', verbose_name='登记人')

    class Meta:
        db_table = 'crm_partner_referral'
        verbose_name = '伙伴报备'
        verbose_name_plural = verbose_name
        constraints = [models.CheckConstraint(condition=models.Q(referral_fee_rate__gte=0) & models.Q(referral_fee_rate__lte=100), name='crm_partner_referral_fee_range')]


class CustomerPortalAccess(CRMTimeStampedModel):
    STATUS_CHOICES = (('active', '有效'), ('revoked', '已撤销'), ('expired', '已过期'))
    contact = models.ForeignKey('customer.Contact', on_delete=models.CASCADE, related_name='crm_portal_accesses', verbose_name='联系人')
    token_digest = models.CharField(max_length=64, unique=True, verbose_name='访问令牌摘要')
    scopes = models.JSONField(default=list, verbose_name='授权范围')
    expires_at = models.DateTimeField(verbose_name='到期时间')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active', verbose_name='状态')
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_portal_accesses_issued', verbose_name='签发人')

    class Meta:
        db_table = 'crm_customer_portal_access'
        verbose_name = '客户门户访问'
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=['status', 'expires_at'], name='crm_portal_access_exp_idx')]


class MarketingJourney(CRMTimeStampedModel):
    STATUS_CHOICES = (('draft', '草稿'), ('active', '启用'), ('paused', '暂停'), ('completed', '已完成'))
    name = models.CharField(max_length=255, verbose_name='旅程名称')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='状态')
    entry_rule = models.JSONField(default=dict, blank=True, verbose_name='入组规则')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_marketing_journeys', verbose_name='负责人')

    class Meta:
        db_table = 'crm_marketing_journey'
        verbose_name = '营销旅程'
        verbose_name_plural = verbose_name


class MarketingJourneyStep(CRMTimeStampedModel):
    ACTION_TYPES = (('wait', '等待'), ('campaign', '营销活动'), ('task', '创建任务'), ('condition', '条件分支'))
    journey = models.ForeignKey('crm.MarketingJourney', on_delete=models.CASCADE, related_name='steps', verbose_name='营销旅程')
    step_no = models.PositiveIntegerField(verbose_name='步骤序号')
    action_type = models.CharField(max_length=20, choices=ACTION_TYPES, verbose_name='动作类型')
    config = models.JSONField(default=dict, blank=True, verbose_name='动作配置')
    wait_days = models.PositiveIntegerField(default=0, verbose_name='等待天数')

    class Meta:
        db_table = 'crm_marketing_journey_step'
        verbose_name = '营销旅程步骤'
        verbose_name_plural = verbose_name
        ordering = ['step_no', 'id']
        constraints = [models.UniqueConstraint(fields=['journey', 'step_no'], condition=models.Q(deleted_at__isnull=True), name='crm_journey_step_active_uniq')]


class JourneyEnrollment(CRMTimeStampedModel):
    STATUS_CHOICES = (('active', '进行中'), ('completed', '已完成'), ('exited', '已退出'), ('suppressed', '已抑制'))
    journey = models.ForeignKey('crm.MarketingJourney', on_delete=models.PROTECT, related_name='enrollments', verbose_name='营销旅程')
    customer = models.ForeignKey('customer.Customer', on_delete=models.PROTECT, related_name='crm_journey_enrollments', verbose_name='客户')
    contact = models.ForeignKey('customer.Contact', on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_journey_enrollments', verbose_name='联系人')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active', verbose_name='状态')
    current_step = models.PositiveIntegerField(default=1, verbose_name='当前步骤')
    next_action_at = models.DateTimeField(null=True, blank=True, verbose_name='下次执行时间')

    class Meta:
        db_table = 'crm_journey_enrollment'
        verbose_name = '营销旅程入组'
        verbose_name_plural = verbose_name
        constraints = [models.UniqueConstraint(fields=['journey', 'customer'], condition=models.Q(deleted_at__isnull=True), name='crm_journey_customer_active_uniq')]


class ForecastSnapshot(CRMAppendOnlyModel):
    snapshot_date = models.DateField(verbose_name='快照日期')
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.PROTECT, related_name='forecast_snapshots', verbose_name='商机')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_forecast_snapshots', verbose_name='负责人')
    department = models.ForeignKey('department.Department', on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_forecast_snapshots', verbose_name='所属部门')
    stage = models.ForeignKey('crm.OpportunityStage', on_delete=models.PROTECT, verbose_name='阶段')
    amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='金额')
    probability = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), verbose_name='概率')
    weighted_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), verbose_name='加权金额')
    forecast_category = models.CharField(
        max_length=20, choices=Opportunity.ForecastCategory.choices,
        default=Opportunity.ForecastCategory.PIPELINE, verbose_name='预测分类'
    )
    expected_close_date = models.DateField(null=True, blank=True, verbose_name='预计成交日期')
    model_version = models.CharField(max_length=100, blank=True, default='', verbose_name='模型版本')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    def clean(self):
        super().clean()
        if self.stage_id and self.opportunity_id:
            if self.stage.pipeline_id != self.opportunity.pipeline_id:
                raise ValidationError({'stage': '快照阶段必须属于商机销售流程'})

    def save(self, *args, **kwargs):
        self.weighted_amount = _money(
            self.amount * self.probability / Decimal('100')
        )
        self.full_clean(validate_constraints=False)
        return super().save(*args, **kwargs)

    class Meta:
        db_table = 'crm_forecast_snapshot'
        verbose_name = '销售预测快照'
        verbose_name_plural = verbose_name
        ordering = ['-snapshot_date', '-id']
        constraints = [
            models.UniqueConstraint(fields=['snapshot_date', 'opportunity'], name='crm_forecast_date_opp_uniq'),
            models.CheckConstraint(condition=models.Q(amount__gte=0) & models.Q(weighted_amount__gte=0), name='crm_forecast_money_nonnegative'),
            models.CheckConstraint(condition=models.Q(probability__gte=0) & models.Q(probability__lte=100), name='crm_forecast_probability_range'),
            models.CheckConstraint(
                condition=models.Q(forecast_category__in=[
                    Opportunity.ForecastCategory.PIPELINE,
                    Opportunity.ForecastCategory.BEST_CASE,
                    Opportunity.ForecastCategory.COMMIT,
                    Opportunity.ForecastCategory.CLOSED,
                ]),
                name='crm_forecast_category_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(
                    weighted_amount=Round(
                        F('amount') * F('probability') / Decimal('100'), 2
                    )
                ),
                name='crm_forecast_weighted_calculated',
            ),
        ]


class CRMModelVersion(models.Model):
    STATUS_CHOICES = (('draft', '草稿'), ('active', '启用'), ('retired', '已退役'))
    name = models.CharField(max_length=100, verbose_name='模型名称')
    version = models.CharField(max_length=50, verbose_name='版本')
    model_type = models.CharField(max_length=100, verbose_name='模型类型')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='状态')
    feature_schema = models.JSONField(default=dict, verbose_name='特征结构')
    config = models.JSONField(default=dict, verbose_name='配置')
    metrics = models.JSONField(default=dict, verbose_name='指标')
    training_start = models.DateTimeField(null=True, blank=True, verbose_name='训练开始时间')
    training_end = models.DateTimeField(null=True, blank=True, verbose_name='训练结束时间')
    activated_at = models.DateTimeField(null=True, blank=True, verbose_name='启用时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'crm_model_version'
        verbose_name = 'CRM模型版本'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        constraints = [models.UniqueConstraint(fields=['name', 'version'], name='crm_model_name_version_uniq')]


class CRMAuditLog(CRMAppendOnlyModel):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_audit_logs', verbose_name='操作人')
    object_type = models.CharField(max_length=100, verbose_name='对象类型')
    object_id = models.CharField(max_length=100, verbose_name='对象ID')
    action = models.CharField(max_length=100, verbose_name='操作')
    before_data = models.JSONField(default=dict, verbose_name='变更前数据')
    after_data = models.JSONField(default=dict, verbose_name='变更后数据')
    request_id = models.CharField(max_length=100, blank=True, default='', verbose_name='请求ID')
    source = models.CharField(max_length=100, blank=True, default='', verbose_name='来源')
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name='IP地址')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'crm_audit_log'
        verbose_name = 'CRM审计日志'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['object_type', 'object_id'], name='crm_audit_object_idx'),
            models.Index(fields=['created_at'], name='crm_audit_created_idx'),
        ]
