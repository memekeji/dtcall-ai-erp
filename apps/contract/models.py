import secrets
from calendar import monthrange
from datetime import date

from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.contrib.auth import get_user_model
from django.utils import timezone


def framework_expiry_cutoff(today=None):
    current = timezone.now()
    today = today or (timezone.localtime(current).date() if timezone.is_aware(current) else current.date())
    month_index = today.year * 12 + today.month - 1 + 2
    year, month = divmod(month_index, 12)
    return date(year, month + 1, min(today.day, monthrange(year, month + 1)[1]))


def get_user_model_lazy():
    """延迟获取用户模型，避免循环导入"""
    return get_user_model()


def generate_product_category_code():
    """Return a readable, collision-resistant product category code."""
    return f"PC-{date.today():%Y%m%d}-{secrets.token_hex(6).upper()}"


def generate_product_code():
    """Return a readable, collision-resistant product code."""
    return f"PR-{date.today():%Y%m%d}-{secrets.token_hex(6).upper()}"


def generate_basic_data_code(prefix):
    """Return a readable code for contract basic data records."""
    return f"{prefix}-{date.today():%Y%m%d}-{secrets.token_hex(6).upper()}"


def generate_unique_basic_data_code(model, prefix, instance=None):
    """Generate a code that is not already used by the given model."""
    while True:
        code = generate_basic_data_code(prefix)
        queryset = model.objects.filter(code=code)
        if instance is not None and instance.pk:
            queryset = queryset.exclude(pk=instance.pk)
        if not queryset.exists():
            return code


class ContractCategory(models.Model):
    """合同分类 - 从basedata迁移"""
    name = models.CharField(max_length=100, verbose_name='分类名称')
    code = models.CharField(
        max_length=50,
        unique=True,
        verbose_name='分类代码',
        blank=True)
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name='上级分类')
    description = models.TextField(blank=True, verbose_name='分类描述')
    template_path = models.CharField(
        max_length=200, blank=True, verbose_name='合同模板路径')
    sort_order = models.IntegerField(default=0, verbose_name='排序')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '合同分类'
        verbose_name_plural = verbose_name
        db_table = 'basedata_contract_category'
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.code:
            from django.utils.text import slugify

            base_code = slugify(self.name).replace('-', '_').upper()
            if len(base_code) > 45:
                base_code = base_code[:45]

            counter = 1
            temp_code = base_code

            while ContractCategory.objects.filter(
                    code=temp_code).exclude(
                    pk=self.pk).exists():
                suffix = f"_{counter}"
                if len(base_code) + len(suffix) > 50:
                    base_code = base_code[:50 - len(suffix)]
                temp_code = base_code + suffix
                counter += 1

            self.code = temp_code

        super().save(*args, **kwargs)


class ProductCategory(models.Model):
    """产品分类 - 从basedata迁移"""
    name = models.CharField(max_length=100, verbose_name='分类名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='分类代码')
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name='上级分类')
    description = models.TextField(blank=True, verbose_name='分类描述')
    sort_order = models.IntegerField(default=0, verbose_name='排序')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '产品分类'
        verbose_name_plural = verbose_name
        db_table = 'basedata_product_category'
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = generate_product_category_code()
        super().save(*args, **kwargs)


class ServiceCategory(models.Model):
    """服务分类 - 从basedata迁移"""
    name = models.CharField(max_length=100, verbose_name='分类名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='分类代码')
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name='上级分类')
    description = models.TextField(blank=True, verbose_name='分类描述')
    sort_order = models.IntegerField(default=0, verbose_name='排序')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '服务分类'
        verbose_name_plural = verbose_name
        db_table = 'basedata_service_category'
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name


class Service(models.Model):
    """服务内容 - 从basedata迁移"""
    name = models.CharField(max_length=200, verbose_name='服务名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='服务代码')
    category = models.ForeignKey(
        'ServiceCategory',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='服务分类')
    unit = models.CharField(max_length=20, blank=True, verbose_name='计量单位')
    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name='服务价格')
    duration = models.IntegerField(
        null=True, blank=True, verbose_name='服务周期(天)')
    description = models.TextField(blank=True, verbose_name='服务描述')
    requirements = models.TextField(blank=True, verbose_name='服务要求')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '服务内容'
        verbose_name_plural = verbose_name
        db_table = 'basedata_service'

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.code = (self.code or '').strip()
        if not self.code:
            self.code = generate_unique_basic_data_code(type(self), 'SV', self)
        super().save(*args, **kwargs)


def validate_supplier_license_file(upload):
    if upload.size > 5 * 1024 * 1024:
        raise ValidationError('营业执照文件不能超过5MB')
    if upload.name.rsplit('.', 1)[-1].lower() not in {'pdf', 'jpg', 'jpeg', 'png'}:
        raise ValidationError('营业执照仅支持PDF、JPG或PNG格式')


class Supplier(models.Model):
    """供应商列表 - 从basedata迁移"""
    name = models.CharField(max_length=200, verbose_name='供应商名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='供应商代码')
    contact_person = models.CharField(max_length=50, verbose_name='联系人')
    contact_phone = models.CharField(max_length=50, verbose_name='联系电话')
    contact_email = models.EmailField(blank=True, verbose_name='联系邮箱')
    address = models.CharField(max_length=500, blank=True, verbose_name='地址')
    tax_number = models.CharField(max_length=50, blank=True, verbose_name='税号')
    bank_account = models.CharField(
        max_length=100, blank=True, verbose_name='银行账号')
    bank_name = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='开户银行')
    license_file = models.FileField(
        upload_to='supplier_licenses/%Y/%m/', blank=True, null=True,
        validators=[validate_supplier_license_file], verbose_name='营业执照')
    payment_method = models.TextField(blank=True, verbose_name='付款方式')
    preferred_logistics = models.TextField(blank=True, verbose_name='优势物流形式')
    preferred_routes = models.TextField(blank=True, verbose_name='优势线路')
    credit_level = models.CharField(
        max_length=20, blank=True, verbose_name='信用等级')
    business_scope = models.TextField(blank=True, verbose_name='经营范围')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '供应商'
        verbose_name_plural = verbose_name
        db_table = 'basedata_supplier'

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.code = (self.code or '').strip()
        if not self.code:
            self.code = generate_unique_basic_data_code(type(self), 'SUP', self)
        super().save(*args, **kwargs)


class SupplierFrameworkContract(models.Model):
    TYPE_OUR = 'our'
    TYPE_AGENT = 'agent'
    TYPE_CHOICES = ((TYPE_OUR, '我司框架合同'), (TYPE_AGENT, '代理框架合同'))
    STATUS_DRAFT = 'draft'
    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = (
        (STATUS_DRAFT, '协商中'), (STATUS_PENDING, '审批中'),
        (STATUS_APPROVED, '已审批'), (STATUS_REJECTED, '已退回'),
    )

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='framework_contracts', verbose_name='供应商')
    contract_type = models.CharField(max_length=10, choices=TYPE_CHOICES, verbose_name='合同类型')
    name = models.CharField(max_length=200, verbose_name='合同名称')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='owned_framework_contracts', verbose_name='经办人')
    approval = models.OneToOneField('approval.Approval', on_delete=models.SET_NULL, null=True, blank=True, related_name='supplier_framework_contract', verbose_name='审批实例')
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True, verbose_name='状态')
    start_date = models.DateField(null=True, blank=True, verbose_name='生效日期')
    end_date = models.DateField(null=True, blank=True, db_index=True, verbose_name='到期日期')
    approved_file = models.FileField(upload_to='supplier_framework_contracts/approved/%Y/%m/', null=True, blank=True, verbose_name='审批盖章版')
    expiry_reminded_at = models.DateTimeField(null=True, blank=True, verbose_name='到期提醒发送时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'contract_supplier_framework'
        verbose_name = '供应商框架合同'
        ordering = ['end_date', 'id']


class SupplierFrameworkContractRevision(models.Model):
    contract = models.ForeignKey(SupplierFrameworkContract, on_delete=models.CASCADE, related_name='revisions', verbose_name='框架合同')
    approval = models.OneToOneField('approval.Approval', on_delete=models.PROTECT, null=True, blank=True, related_name='supplier_framework_revision', verbose_name='版本审批')
    approved_file = models.FileField(upload_to='supplier_framework_contracts/approved/%Y/%m/', blank=True, verbose_name='审批归档文件')
    version = models.PositiveIntegerField(verbose_name='版本号')
    file = models.FileField(upload_to='supplier_framework_contracts/revisions/%Y/%m/', verbose_name='协议文件')
    content = models.TextField(blank=True, verbose_name='识别/修订内容')
    change_notes = models.TextField(verbose_name='修改说明')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name='提交人')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'contract_supplier_framework_revision'
        verbose_name = '供应商框架合同版本'
        ordering = ['-version']
        constraints = [models.UniqueConstraint(fields=['contract', 'version'], name='supplier_framework_revision_version_uniq')]

    def __str__(self):
        return f'{self.contract.name} V{self.version}'


class PurchaseCategory(models.Model):
    """采购品分类 - 从basedata迁移"""
    name = models.CharField(max_length=100, verbose_name='分类名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='分类代码')
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name='上级分类')
    description = models.TextField(blank=True, verbose_name='分类描述')
    sort_order = models.IntegerField(default=0, verbose_name='排序')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '采购品分类'
        verbose_name_plural = verbose_name
        db_table = 'basedata_purchase_category'
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.code = (self.code or '').strip()
        if not self.code:
            self.code = generate_unique_basic_data_code(type(self), 'PURC-CAT', self)
        super().save(*args, **kwargs)


class PurchaseItem(models.Model):
    """采购品列表 - 从basedata迁移"""
    name = models.CharField(max_length=200, verbose_name='采购品名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='采购品代码')
    category = models.ForeignKey(
        PurchaseCategory,
        on_delete=models.CASCADE,
        verbose_name='采购品分类')
    specification = models.CharField(
        max_length=500, blank=True, verbose_name='规格型号')
    unit = models.CharField(max_length=20, blank=True, verbose_name='计量单位')
    reference_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name='参考价格')
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='主要供应商')
    description = models.TextField(blank=True, verbose_name='采购品描述')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '采购品'
        verbose_name_plural = verbose_name
        db_table = 'basedata_purchase_item'

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.code = (self.code or '').strip()
        if not self.code:
            self.code = generate_unique_basic_data_code(type(self), 'PURC-ITEM', self)
        super().save(*args, **kwargs)


class ContractCate(models.Model):
    title = models.CharField(max_length=100, verbose_name='合同类别名称', default='')
    status = models.SmallIntegerField(
        default=1, verbose_name='状态：-1删除 0禁用 1启用')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    delete_time = models.BigIntegerField(
        verbose_name='删除时间',
        default=0,
        help_text='原表bigint NOT NULL DEFAULT 0')

    class Meta:
        db_table = 'mimu_contract_cate'
        verbose_name = '合同类别'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.title


class Contract(models.Model):
    approval = models.OneToOneField(
        'approval.Approval', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='sales_contract_record', verbose_name='审批实例')
    pid = models.IntegerField(default=0, verbose_name='父协议id')
    code = models.CharField(max_length=255, verbose_name='合同编号', default='')
    name = models.CharField(max_length=255, verbose_name='合同名称', default='')
    cate_id = models.IntegerField(default=0, verbose_name='分类id')
    types = models.SmallIntegerField(
        default=1, verbose_name='合同性质:1普通合同2商品合同3服务合同')
    subject_id = models.CharField(
        max_length=255,
        default='',
        verbose_name='签约主体')
    customer_id = models.IntegerField(default=0, db_index=True, verbose_name='关联客户ID')
    customer = models.CharField(
        max_length=255,
        default='',
        verbose_name='客户名称')
    contact_name = models.CharField(
        max_length=255, default='', verbose_name='客户代表')
    contact_mobile = models.CharField(
        max_length=255, default='', verbose_name='客户电话')
    contact_address = models.CharField(
        max_length=255, default='', verbose_name='客户地址')
    start_time = models.BigIntegerField(verbose_name='合同开始时间', default=0)
    end_time = models.BigIntegerField(verbose_name='合同结束时间', default=0)
    admin_id = models.IntegerField(default=0, verbose_name='创建人')
    prepared_uid = models.IntegerField(default=0, verbose_name='合同制定人')
    sign_uid = models.IntegerField(default=0, verbose_name='合同签订人')
    keeper_uid = models.IntegerField(default=0, verbose_name='合同保管人')
    
    # AI 智能分析扩展字段
    ai_risk_level = models.CharField(max_length=20, default='unknown', verbose_name='AI风险评级(高/中/低)')
    ai_risk_points = models.JSONField(default=list, blank=True, verbose_name='AI识别风险点')
    ai_key_terms = models.JSONField(default=list, blank=True, verbose_name='AI提取关键条款')
    
    share_ids = models.CharField(
        max_length=500,
        default='',
        verbose_name='共享人员ID')
    file_ids = models.CharField(
        max_length=500,
        default='',
        verbose_name='相关附件ID')
    scan_file = models.FileField(
        upload_to='contract_scans/%Y/%m/',
        null=True,
        blank=True,
        verbose_name='合同扫描件')
    sign_time = models.BigIntegerField(verbose_name='合同签订时间', default=0)
    did = models.IntegerField(default=0, verbose_name='合同所属部门')
    cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        verbose_name='合同金额')
    content = models.TextField(default='', verbose_name='合同内容')
    is_tax = models.SmallIntegerField(default=0, verbose_name='是否含税：0未含税,1含税')
    tax = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        verbose_name='税点')
    stop_uid = models.IntegerField(default=0, verbose_name='中止人')
    stop_time = models.BigIntegerField(verbose_name='中止时间', default=0)
    stop_remark = models.TextField(default='', verbose_name='中止备注信息')
    void_uid = models.IntegerField(default=0, verbose_name='作废人')
    void_time = models.BigIntegerField(verbose_name='作废时间', default=0)
    void_remark = models.TextField(default='', verbose_name='作废备注信息')
    archive_uid = models.IntegerField(default=0, verbose_name='归档人')
    archive_time = models.BigIntegerField(verbose_name='归档时间', default=0)
    remark = models.TextField(default='', verbose_name='备注信息')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    delete_time = models.BigIntegerField(
        verbose_name='删除时间',
        default=0,
        help_text='原表bigint NOT NULL DEFAULT 0')
    check_status = models.SmallIntegerField(
        default=0, verbose_name='审核状态:0待审核,1审核中,2审核通过,3审核不通过,4撤销审核')
    check_flow_id = models.IntegerField(default=0, verbose_name='审核流程id')
    check_step_sort = models.IntegerField(default=0, verbose_name='当前审批步骤')
    check_uids = models.CharField(
        max_length=500,
        default='',
        verbose_name='当前审批人ID')
    check_last_uid = models.CharField(
        max_length=500, default='', verbose_name='上一审批人')
    check_history_uids = models.CharField(
        max_length=500, default='', verbose_name='历史审批人ID')
    check_copy_uids = models.CharField(
        max_length=500, default='', verbose_name='抄送人ID')
    check_time = models.BigIntegerField(default=0, verbose_name='审核通过时间')
    auto_generated = models.BooleanField(default=False, verbose_name='是否自动生成')

    class Meta:
        db_table = 'mimu_contract'
        verbose_name = '销售合同'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.name

    @classmethod
    def active(cls):
        """返回未软删除的合同 QuerySet。"""
        return cls.objects.filter(delete_time=0)

    @property
    def scan_file_name(self):
        if not self.scan_file:
            return ''
        return self.scan_file.name.rsplit('/', 1)[-1]


class Product(models.Model):
    name = models.CharField(max_length=100, verbose_name='产品名称', default='')
    code = models.CharField(max_length=50, verbose_name='产品编码', default='')
    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.SET_NULL,
        null=True,
        related_name='products',
        verbose_name='产品分类')
    specs = models.CharField(max_length=100, blank=True, verbose_name='产品规格')
    unit = models.CharField(max_length=20, blank=True, verbose_name='单位')
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='单价')
    remark = models.TextField(blank=True, verbose_name='备注')
    admin = models.ForeignKey(
        'user.Admin',
        on_delete=models.SET_NULL,
        null=True,
        related_name='product_admin',
        verbose_name='管理员')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    delete_time = models.DateTimeField(
        null=True, blank=True, verbose_name='删除时间')

    class Meta:
        db_table = 'contract_product'
        verbose_name = '合同产品'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.code:
            code = generate_product_code()
            while type(self).objects.exclude(pk=self.pk).filter(code=code).exists():
                code = generate_product_code()
            self.code = code
        super().save(*args, **kwargs)


class ProductCate(models.Model):
    title = models.CharField(max_length=50, verbose_name='分类名称', default='')
    pid = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='父级分类')
    status = models.SmallIntegerField(default=1, verbose_name='状态')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    delete_time = models.DateTimeField(
        null=True, blank=True, verbose_name='删除时间')

    class Meta:
        db_table = 'contract_product_cate'
        verbose_name = '合同产品分类'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.title


class Services(models.Model):
    title = models.CharField(max_length=100, verbose_name='服务名称', default='')
    code = models.CharField(max_length=50, verbose_name='服务编码', default='')
    unit = models.CharField(max_length=20, blank=True, verbose_name='单位')
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='单价')
    remark = models.TextField(blank=True, verbose_name='备注')
    admin = models.ForeignKey(
        'user.Admin',
        on_delete=models.SET_NULL,
        null=True,
        related_name='services_admin',
        verbose_name='管理员')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    delete_time = models.DateTimeField(
        null=True, blank=True, verbose_name='删除时间')

    class Meta:
        db_table = 'contract_services'
        verbose_name = '合同服务'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.title


class Purchase(models.Model):
    approval = models.OneToOneField(
        'approval.Approval', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='purchase_contract_record', verbose_name='审批实例')
    name = models.CharField(max_length=100, verbose_name='采购名称', default='')
    code = models.CharField(max_length=50, verbose_name='采购编号', default='')
    cate = models.ForeignKey(
        ContractCate,
        on_delete=models.SET_NULL,
        null=True,
        verbose_name='采购分类')
    project = models.ForeignKey(
        'project.Project',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='purchases',
        verbose_name='关联项目')
    types = models.SmallIntegerField(default=0, verbose_name='采购类型')
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(0)],
        verbose_name='采购金额')
    sign_time = models.DateField(verbose_name='签订日期')
    payment_due_date = models.DateField(
        null=True, blank=True, verbose_name='付款到期日')
    start_time = models.DateField(verbose_name='开始日期')
    end_time = models.DateField(verbose_name='结束日期')
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='purchase_admin',
        verbose_name='管理员')
    sign_uid = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='purchase_sign',
        verbose_name='签订人')
    prepared_uid = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='purchase_prepared',
        verbose_name='编制人')
    keeper_uid = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='purchase_keeper',
        verbose_name='保管人')
    share_ids = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='共享人员ID')
    check_status = models.SmallIntegerField(default=0, verbose_name='审核状态')
    check_uids = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='待审核人员ID')
    check_history_uids = models.CharField(
        max_length=255, blank=True, verbose_name='已审核人员ID')
    file_ids = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='附件ID')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    delete_time = models.DateTimeField(
        null=True, blank=True, verbose_name='删除时间')
    archive_time = models.DateTimeField(
        null=True, blank=True, verbose_name='归档时间')
    stop_time = models.DateTimeField(
        null=True, blank=True, verbose_name='终止时间')
    void_time = models.DateTimeField(
        null=True, blank=True, verbose_name='作废时间')
    archive_uid = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='purchase_archive',
        verbose_name='归档人')
    stop_uid = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='purchase_stop',
        verbose_name='终止人')
    void_uid = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='purchase_void',
        verbose_name='作废人')

    class Meta:
        db_table = 'contract_purchase'
        verbose_name = '合同采购'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.name


# ──────────────────────────────────────────────
# AI 合同审查模型
# ──────────────────────────────────────────────

class ContractAIReview(models.Model):
    """AI合同审查结果 - 存储逐条审查意见和总体评估"""

    REVIEW_TYPE_CHOICES = (
        ("full", "完整审查"),
        ("quick", "快速评估"),
    )

    contract = models.ForeignKey(
        "Contract",
        on_delete=models.CASCADE,
        related_name="ai_reviews",
        verbose_name="关联合同")
    review_version = models.IntegerField(default=1, verbose_name="审查版本")
    review_type = models.CharField(
        max_length=20,
        choices=REVIEW_TYPE_CHOICES,
        default="full",
        verbose_name="审查类型")
    contract_info = models.JSONField(default=dict, blank=True, verbose_name="合同信息摘要")
    overall_risk_level = models.CharField(max_length=20, default="unknown", verbose_name="总体风险评级")
    overall_summary = models.TextField(default="", verbose_name="总体评估意见")
    clause_reviews = models.JSONField(default=list, blank=True, verbose_name="逐条审查意见")
    review_conclusion = models.JSONField(default=list, blank=True, verbose_name="审查结论汇总")
    final_recommendation = models.TextField(default="", verbose_name="最终建议")
    data_cross_check = models.JSONField(default=list, blank=True, verbose_name="数据交叉校验结果")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="审查人")
    reviewed_at = models.DateTimeField(auto_now_add=True, verbose_name="审查时间")
    raw_response = models.TextField(default="", blank=True, verbose_name="AI原始响应")
    is_latest = models.BooleanField(default=True, verbose_name="是否最新版本")

    class Meta:
        db_table = "contract_ai_review"
        verbose_name = "AI合同审查记录"
        verbose_name_plural = verbose_name
        ordering = ["-reviewed_at"]

    def __str__(self):
        return f"{self.contract.name} - {self.get_review_type_display()}第{self.review_version}次"


class ContractDiffRecord(models.Model):
    """合同差异比对记录"""
    contract = models.ForeignKey(
        "Contract",
        on_delete=models.CASCADE,
        related_name="diff_records",
        verbose_name="关联合同")
    compare_file = models.FileField(
        upload_to="contract_diffs/%Y/%m/",
        verbose_name="对比文件")
    original_text = models.TextField(default="", verbose_name="原始文本")
    compare_text = models.TextField(default="", verbose_name="对比文本")
    diff_result = models.JSONField(default=list, blank=True, verbose_name="差异结果")
    risk_flags = models.JSONField(default=list, blank=True, verbose_name="风险标记")
    compared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="比对人")
    compared_at = models.DateTimeField(auto_now_add=True, verbose_name="比对时间")

    class Meta:
        db_table = "contract_diff_record"
        verbose_name = "合同差异比对记录"
        verbose_name_plural = verbose_name
        ordering = ["-compared_at"]

    def __str__(self):
        return f"{self.contract.name} - 差异比对"


class ContractLegalConsultRecord(models.Model):
    """AI法律咨询与知识查询历史记录"""

    QUERY_TYPE_CHOICES = (
        ("consultation", "法律咨询"),
        ("knowledge", "知识查询"),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contract_legal_consult_records",
        verbose_name="咨询人")
    contract = models.ForeignKey(
        "Contract",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="legal_consult_records",
        verbose_name="关联合同")
    query_type = models.CharField(
        max_length=20,
        choices=QUERY_TYPE_CHOICES,
        default="consultation",
        verbose_name="查询类型")
    question = models.TextField(default="", verbose_name="问题/查询内容")
    context = models.TextField(default="", blank=True, verbose_name="补充上下文")
    answer = models.TextField(default="", verbose_name="AI回复内容")
    success = models.BooleanField(default=True, verbose_name="是否成功")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        db_table = "contract_legal_consult_record"
        verbose_name = "AI法律咨询记录"
        verbose_name_plural = verbose_name
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.get_query_type_display()} - {self.user} - {self.created_at:%Y-%m-%d %H:%M}"


class ContractTitleChange(models.Model):
    """已交割合同仅变更结算抬头时的版本链，后续单据通过版本号追溯。"""
    contract = models.ForeignKey(
        Contract, on_delete=models.PROTECT, related_name='title_changes', verbose_name='合同')
    version = models.PositiveIntegerField(verbose_name='版本号')
    old_subject_id = models.CharField(max_length=64, blank=True, verbose_name='原主体')
    new_subject_id = models.CharField(max_length=64, blank=True, verbose_name='新主体')
    old_title = models.CharField(max_length=255, blank=True, verbose_name='原抬头')
    new_title = models.CharField(max_length=255, blank=True, verbose_name='新抬头')
    reason = models.CharField(max_length=255, verbose_name='变更原因')
    effective_at = models.DateTimeField(auto_now_add=True, verbose_name='生效时间')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='created_contract_title_changes', verbose_name='操作人')

    class Meta:
        db_table = 'contract_title_change'
        ordering = ['contract_id', '-version']
        constraints = [
            models.UniqueConstraint(fields=['contract', 'version'], name='contract_title_change_version_unique'),
        ]
