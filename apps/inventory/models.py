from django.db import models
from apps.user.models import Admin


class Warehouse(models.Model):
    """仓库信息"""
    STATUS_CHOICES = (
        (1, '启用'),
        (0, '禁用'),
    )

    TYPE_CHOICES = (
        ('main', '主仓库'),
        ('branch', '分仓库'),
        ('virtual', '虚拟仓库'),
        ('production', '生产仓库'),
        ('quality', '质检仓库'),
    )

    name = models.CharField(max_length=100, verbose_name='仓库名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='仓库编码')
    warehouse_type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        default='main',
        verbose_name='仓库类型')
    address = models.CharField(max_length=500, blank=True, verbose_name='仓库地址')
    manager = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='仓库管理员')
    phone = models.CharField(max_length=50, blank=True, verbose_name='联系电话')
    email = models.EmailField(blank=True, verbose_name='电子邮箱')
    capacity = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='仓库容量')
    used_capacity = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='已用容量')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    is_default = models.BooleanField(default=False, verbose_name='是否默认仓库')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_warehouse'
        verbose_name = '仓库管理'
        verbose_name_plural = verbose_name
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.name}"

    @property
    def usage_rate(self):
        if self.capacity > 0:
            return (self.used_capacity / self.capacity) * 100
        return 0


class WarehouseLocation(models.Model):
    """库位层级结构"""
    STATUS_CHOICES = (
        (1, '启用'),
        (0, '禁用'),
    )

    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name='locations',
        verbose_name='所属仓库')
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name='上级库位')
    name = models.CharField(max_length=100, verbose_name='库位名称')
    code = models.CharField(max_length=50, verbose_name='库位编码')
    location_type = models.CharField(max_length=20, choices=[
        ('area', '区域'),
        ('shelf', '货架'),
        ('layer', '层'),
        ('bin', '货位'),
    ], default='area', verbose_name='库位类型')
    capacity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='容量')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    sort = models.IntegerField(default=0, verbose_name='排序')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_warehouse_location'
        verbose_name = '库位管理'
        verbose_name_plural = verbose_name
        unique_together = ['warehouse', 'code']
        ordering = ['warehouse', 'code']

    def __str__(self):
        return f"{self.warehouse.name} - {self.code} {self.name}"

    @property
    def full_path(self):
        paths = []
        current = self
        while current:
            paths.insert(0, current.name)
            current = current.parent
        return ' > '.join(paths)


class InventoryCategory(models.Model):
    """库存类别体系"""
    STATUS_CHOICES = (
        (1, '启用'),
        (0, '禁用'),
    )

    TYPE_CHOICES = (
        ('material', '原材料'),
        ('product', '产成品'),
        ('semi', '半成品'),
        ('pack', '包装物'),
        ('consumable', '消耗品'),
        ('other', '其他'),
    )

    name = models.CharField(max_length=100, verbose_name='类别名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='类别编码')
    category_type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        default='material',
        verbose_name='类别类型')
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name='上级类别')
    description = models.TextField(blank=True, verbose_name='类别描述')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    sort = models.IntegerField(default=0, verbose_name='排序')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_category'
        verbose_name = '库存类别'
        verbose_name_plural = verbose_name
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.name}"


class InventoryItem(models.Model):
    """库存物料"""
    STATUS_CHOICES = (
        (1, '启用'),
        (0, '禁用'),
    )

    name = models.CharField(max_length=200, verbose_name='物料名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='物料编码')
    category = models.ForeignKey(
        InventoryCategory,
        on_delete=models.SET_NULL,
        null=True,
        verbose_name='物料类别')
    specification = models.CharField(
        max_length=200, blank=True, verbose_name='规格型号')
    unit = models.CharField(max_length=20, verbose_name='计量单位')
    invoice_unit = models.CharField(max_length=20, blank=True, verbose_name='开票单位')
    unit_conversion_rate = models.DecimalField(
        max_digits=18, decimal_places=8, default=1, verbose_name='库存转开票单位换算率')
    brand_aliases = models.JSONField(default=list, blank=True, verbose_name='品牌/货物名称别名')
    weight = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=0,
        verbose_name='重量')
    length = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='长度')
    width = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='宽度')
    height = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='高度')
    volume = models.DecimalField(
        max_digits=15,
        decimal_places=6,
        default=0,
        verbose_name='体积')
    barcode = models.CharField(max_length=100, blank=True, verbose_name='条形码')
    qr_code = models.CharField(max_length=100, blank=True, verbose_name='二维码')
    standard_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='标准成本')
    average_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='平均成本')
    latest_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='最近成本')
    retail_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='零售价格')
    wholesale_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='批发价格')
    min_stock = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='最低库存')
    max_stock = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='最高库存')
    reorder_point = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='再订货点')
    safety_stock = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name='安全库存')
    shelf_life = models.IntegerField(default=0, verbose_name='保质期(天)')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    image = models.CharField(max_length=500, blank=True, verbose_name='物料图片')
    description = models.TextField(blank=True, verbose_name='物料描述')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_item'
        verbose_name = '库存物料'
        verbose_name_plural = verbose_name
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.name}"


class Inventory(models.Model):
    """库存记录"""
    STATUS_CHOICES = (
        ('normal', '正常'),
        ('locked', '锁定'),
        ('quarantine', '隔离'),
    )

    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        related_name='inventories',
        verbose_name='物料')
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name='inventories',
        verbose_name='仓库')
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='库位')
    batch_number = models.CharField(
        max_length=50, blank=True, verbose_name='批次号')
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='库存数量')
    locked_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='锁定数量')
    available_quantity = models.DecimalField(
        max_digits=12, decimal_places=4, default=0, verbose_name='可用数量')
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='单位成本')
    total_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='总成本')
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='normal',
        verbose_name='库存状态')
    production_date = models.DateField(
        null=True, blank=True, verbose_name='生产日期')
    expiry_date = models.DateField(null=True, blank=True, verbose_name='过期日期')
    last_movement_date = models.DateTimeField(
        null=True, blank=True, verbose_name='最后变动日期')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_inventory'
        verbose_name = '库存记录'
        verbose_name_plural = verbose_name
        unique_together = ['item', 'warehouse', 'location', 'batch_number']
        indexes = [
            models.Index(fields=['item', 'warehouse']),
            models.Index(fields=['batch_number']),
            models.Index(fields=['status']),
        ]
        constraints = [
            models.CheckConstraint(
                check=models.Q(quantity__gte=0),
                name='inventory_quantity_nonneg',
            ),
        ]

    def __str__(self):
        return f"{self.item.code} - {self.warehouse.code} - {self.quantity}"

    def save(self, *args, **kwargs):
        self.available_quantity = self.quantity - self.locked_quantity
        self.total_cost = self.quantity * self.unit_cost
        super().save(*args, **kwargs)


class InventoryCostAdjustment(models.Model):
    """按库存批次审批后生效的成本调整单。"""
    STATUS_CHOICES = (
        ('pending', '待审批'),
        ('approved', '已审批'),
        ('cancelled', '已取消'),
    )

    code = models.CharField(max_length=50, unique=True, verbose_name='成本调整单号')
    inventory = models.ForeignKey(
        Inventory,
        on_delete=models.PROTECT,
        related_name='cost_adjustments',
        verbose_name='库存批次',
    )
    before_unit_cost = models.DecimalField(
        max_digits=12, decimal_places=4, verbose_name='调整前单位成本')
    new_unit_cost = models.DecimalField(
        max_digits=12, decimal_places=4, verbose_name='调整后单位成本')
    quantity = models.DecimalField(
        max_digits=12, decimal_places=4, default=0, verbose_name='调整时库存数量')
    adjustment_amount = models.DecimalField(
        max_digits=15, decimal_places=2, default=0, verbose_name='成本调整金额')
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    creator = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_inventory_cost_adjustments',
        verbose_name='制单人',
    )
    approver = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_inventory_cost_adjustments',
        verbose_name='审批人',
    )
    approve_time = models.DateTimeField(null=True, blank=True, verbose_name='审批时间')
    remark = models.TextField(blank=True, verbose_name='调整说明')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_cost_adjustment'
        verbose_name = '库存成本调整单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return self.code


class InventoryAccountingProfile(models.Model):
    """库存业务生成总账草稿凭证时使用的科目映射。"""
    inventory_account = models.ForeignKey(
        'finance.ChartOfAccount', on_delete=models.PROTECT,
        related_name='inventory_asset_profiles', null=True, blank=True,
        verbose_name='存货科目')
    purchase_clearing_account = models.ForeignKey(
        'finance.ChartOfAccount', on_delete=models.PROTECT,
        related_name='inventory_purchase_clearing_profiles', null=True, blank=True,
        verbose_name='采购暂估科目')
    cost_of_sales_account = models.ForeignKey(
        'finance.ChartOfAccount', on_delete=models.PROTECT,
        related_name='inventory_cost_profiles', null=True, blank=True,
        verbose_name='主营业务成本科目')
    cost_variance_account = models.ForeignKey(
        'finance.ChartOfAccount', on_delete=models.PROTECT,
        related_name='inventory_variance_profiles', null=True, blank=True,
        verbose_name='存货成本差异科目')
    is_active = models.BooleanField(default=True, verbose_name='启用自动凭证')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_accounting_profile'
        verbose_name = '库存会计配置'
        verbose_name_plural = verbose_name

    def is_complete(self):
        return all([
            self.inventory_account_id,
            self.purchase_clearing_account_id,
            self.cost_of_sales_account_id,
            self.cost_variance_account_id,
        ])


class StockTransaction(models.Model):
    """库存交易/变动记录"""
    TRANSACTION_TYPES = (
        ('stock_in', '入库'),
        ('stock_out', '出库'),
        ('transfer', '调拨'),
        ('adjustment', '调整'),
        ('check', '盘点'),
        ('lock', '锁定'),
        ('unlock', '解锁'),
        ('return', '退货'),
        ('scrap', '报废'),
    )

    TRANSACTION_TYPE_CHOICES = [
        ('stock_in', '入库'),
        ('stock_out', '出库'),
        ('transfer', '调拨'),
        ('adjustment', '调整'),
        ('check', '盘点'),
        ('lock', '锁定'),
        ('unlock', '解锁'),
        ('return', '退货'),
        ('scrap', '报废'),
    ]

    transaction_type = models.CharField(
        max_length=20,
        choices=TRANSACTION_TYPE_CHOICES,
        verbose_name='交易类型')
    transaction_code = models.CharField(max_length=50, verbose_name='交易编号')
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        related_name='transactions',
        verbose_name='物料')
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name='transactions',
        verbose_name='仓库')
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='库位')
    batch_number = models.CharField(
        max_length=50, blank=True, verbose_name='批次号')
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='交易数量')
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='单位成本')
    total_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='总成本')
    before_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='变动前数量')
    after_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='变动后数量')
    reference_type = models.CharField(
        max_length=50, blank=True, verbose_name='关联单据类型')
    reference_id = models.BigIntegerField(default=0, verbose_name='关联单据ID')
    reference_code = models.CharField(
        max_length=50, blank=True, verbose_name='关联单据编号')
    operator = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        verbose_name='操作人')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'inventory_stock_transaction'
        verbose_name = '库存交易记录'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['transaction_code']),
            models.Index(fields=['item', 'create_time']),
            models.Index(fields=['transaction_type', 'create_time']),
        ]

    def __str__(self):
        return f"{self.transaction_code} - {self.item.code} - {self.quantity}"


class StockIn(models.Model):
    """入库单"""
    STATUS_CHOICES = (
        (1, '待审核'),
        (2, '已审核'),
        (3, '已入库'),
        (4, '已取消'),
    )

    IN_TYPE_CHOICES = (
        ('purchase', '采购入库'),
        ('production', '生产入库'),
        ('return', '退货入库'),
        ('transfer', '调拨入库'),
        ('other', '其他入库'),
    )

    code = models.CharField(max_length=50, unique=True, verbose_name='入库单号')
    stock_in_type = models.CharField(
        max_length=20,
        choices=IN_TYPE_CHOICES,
        verbose_name='入库类型')
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        verbose_name='入库仓库')
    supplier = models.ForeignKey(
        'contract.Supplier',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='供应商')
    purchase_order = models.ForeignKey(
        'PurchaseOrder',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='采购订单')
    return_stock_out = models.ForeignKey(
        'StockOut',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='return_stock_ins',
        verbose_name='来源出库单',
    )
    production_plan = models.ForeignKey(
        'production.ProductionPlan',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='生产计划')
    total_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='总金额')
    total_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='总数量')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    checker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='checked_stockins',
        verbose_name='审核人')
    check_time = models.DateTimeField(
        null=True, blank=True, verbose_name='审核时间')
    stocker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stocked_stockins',
        verbose_name='入库人')
    stock_time = models.DateTimeField(
        null=True, blank=True, verbose_name='入库时间')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_stock_in'
        verbose_name = '入库单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return f"{self.code} - {self.get_stock_in_type_display()}"


class StockInItem(models.Model):
    """入库单明细"""
    stock_in = models.ForeignKey(
        StockIn,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='入库单')
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        verbose_name='物料')
    purchase_order_item = models.ForeignKey(
        'PurchaseOrderItem',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_in_items',
        verbose_name='采购订单明细')
    return_stock_out_item = models.ForeignKey(
        'StockOutItem',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='return_stock_in_items',
        verbose_name='来源出库明细',
    )
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='库位')
    batch_number = models.CharField(
        max_length=50, blank=True, verbose_name='批次号')
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='入库数量')
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='单位成本')
    amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='金额')
    production_date = models.DateField(
        null=True, blank=True, verbose_name='生产日期')
    expiry_date = models.DateField(null=True, blank=True, verbose_name='过期日期')
    remark = models.TextField(blank=True, verbose_name='备注')

    class Meta:
        db_table = 'inventory_stock_in_item'
        verbose_name = '入库单明细'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"{self.stock_in.code} - {self.item.code} - {self.quantity}"


class StockOut(models.Model):
    """出库单"""
    STATUS_CHOICES = (
        (1, '待审核'),
        (2, '已审核'),
        (3, '已出库'),
        (4, '已取消'),
    )

    OUT_TYPE_CHOICES = (
        ('sale', '销售出库'),
        ('purchase_return', '采购退货出库'),
        ('production', '生产领料'),
        ('transfer', '调拨出库'),
        ('scrap', '报废出库'),
        ('other', '其他出库'),
    )

    code = models.CharField(max_length=50, unique=True, verbose_name='出库单号')
    stock_out_type = models.CharField(
        max_length=20,
        choices=OUT_TYPE_CHOICES,
        verbose_name='出库类型')
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        verbose_name='出库仓库')
    customer = models.ForeignKey(
        'customer.Customer',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='客户')
    sales_order = models.ForeignKey(
        'SalesOrder',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='销售订单')
    return_stock_in = models.ForeignKey(
        StockIn,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='return_stock_outs',
        verbose_name='来源入库单',
    )
    production_task = models.ForeignKey(
        'production.ProductionTask',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='生产任务')
    total_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='总金额')
    total_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='总数量')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    checker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='checked_stockouts',
        verbose_name='审核人')
    check_time = models.DateTimeField(
        null=True, blank=True, verbose_name='审核时间')
    stocker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stocked_stockouts',
        verbose_name='出库人')
    stock_time = models.DateTimeField(
        null=True, blank=True, verbose_name='出库时间')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_stock_out'
        verbose_name = '出库单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return f"{self.code} - {self.get_stock_out_type_display()}"


class StockOutItem(models.Model):
    """出库单明细"""
    stock_out = models.ForeignKey(
        StockOut,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='出库单')
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        verbose_name='物料')
    sales_order_item = models.ForeignKey(
        'SalesOrderItem',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_out_items',
        verbose_name='销售订单明细')
    return_stock_in_item = models.ForeignKey(
        StockInItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='return_stock_out_items',
        verbose_name='来源入库明细',
    )
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='库位')
    batch_number = models.CharField(
        max_length=50, blank=True, verbose_name='批次号')
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='出库数量')
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='单位成本')
    amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='金额')
    remark = models.TextField(blank=True, verbose_name='备注')

    class Meta:
        db_table = 'inventory_stock_out_item'
        verbose_name = '出库单明细'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"{self.stock_out.code} - {self.item.code} - {self.quantity}"


class StockTransfer(models.Model):
    """调拨单"""
    STATUS_CHOICES = (
        (1, '待审核'),
        (2, '已审核'),
        (3, '调拨中'),
        (4, '已完成'),
        (5, '已取消'),
    )

    code = models.CharField(max_length=50, unique=True, verbose_name='调拨单号')
    from_warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name='transfer_out',
        verbose_name='调出仓库')
    to_warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name='transfer_in',
        verbose_name='调入仓库')
    total_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='总数量')
    total_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='总金额')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    requester = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        related_name='requested_transfers',
        verbose_name='申请人')
    request_time = models.DateTimeField(auto_now_add=True, verbose_name='申请时间')
    checker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='checked_transfers',
        verbose_name='审核人')
    check_time = models.DateTimeField(
        null=True, blank=True, verbose_name='审核时间')
    executor = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='executed_transfers',
        verbose_name='执行人')
    execute_time = models.DateTimeField(
        null=True, blank=True, verbose_name='执行时间')
    complete_time = models.DateTimeField(
        null=True, blank=True, verbose_name='完成时间')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_stock_transfer'
        verbose_name = '调拨单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return f"{self.code} - {self.from_warehouse.name} → {self.to_warehouse.name}"


class StockTransferItem(models.Model):
    """调拨单明细"""
    stock_transfer = models.ForeignKey(
        StockTransfer,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='调拨单')
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        verbose_name='物料')
    from_location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transfer_from',
        verbose_name='调出库位')
    to_location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transfer_to',
        verbose_name='调入库位')
    batch_number = models.CharField(
        max_length=50, blank=True, verbose_name='批次号')
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='调拨数量')
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='单位成本')
    amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='金额')
    transferred_quantity = models.DecimalField(
        max_digits=12, decimal_places=4, default=0, verbose_name='已调拨数量')
    remark = models.TextField(blank=True, verbose_name='备注')

    class Meta:
        db_table = 'inventory_stock_transfer_item'
        verbose_name = '调拨单明细'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"{self.stock_transfer.code} - {self.item.code} - {self.quantity}"


class StockCheck(models.Model):
    """盘点单"""
    STATUS_CHOICES = (
        (1, '待盘点'),
        (2, '盘点中'),
        (3, '已完成'),
        (4, '已取消'),
        (5, '待审批'),
    )

    CHECK_TYPE_CHOICES = (
        ('partial', '部分盘点'),
        ('full', '全仓盘点'),
        ('cycle', '循环盘点'),
    )

    code = models.CharField(max_length=50, unique=True, verbose_name='盘点单号')
    check_type = models.CharField(
        max_length=20,
        choices=CHECK_TYPE_CHOICES,
        default='partial',
        verbose_name='盘点类型')
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        verbose_name='盘点仓库')
    category = models.ForeignKey(
        InventoryCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='盘点类别')
    total_items = models.IntegerField(default=0, verbose_name='盘点项数')
    checked_items = models.IntegerField(default=0, verbose_name='已盘点项数')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    profit_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='盘盈金额')
    loss_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='盘亏金额')
    checker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        related_name='checked_stockchecks',
        verbose_name='盘点人')
    check_time = models.DateTimeField(
        null=True, blank=True, verbose_name='盘点时间')
    complete_time = models.DateTimeField(
        null=True, blank=True, verbose_name='完成时间')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_stock_check'
        verbose_name = '盘点单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return f"{self.code} - {self.warehouse.name}"


class StockCheckItem(models.Model):
    """盘点单明细"""
    STATUS_CHOICES = (
        (1, '待盘点'),
        (2, '已盘点'),
        (3, '差异'),
        (4, '盘盈'),
        (5, '盘亏'),
    )

    stock_check = models.ForeignKey(
        StockCheck,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='盘点单')
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        verbose_name='物料')
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='库位')
    batch_number = models.CharField(
        max_length=50, blank=True, verbose_name='批次号')
    system_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='系统数量')
    actual_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='实盘数量')
    difference = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='差异数量')
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='单位成本')
    difference_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='差异金额')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='盘点状态')
    checker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        verbose_name='盘点人')
    check_time = models.DateTimeField(
        null=True, blank=True, verbose_name='盘点时间')
    remark = models.TextField(blank=True, verbose_name='备注')

    class Meta:
        db_table = 'inventory_stock_check_item'
        verbose_name = '盘点单明细'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"{self.stock_check.code} - {self.item.code}"


class PurchaseOrder(models.Model):
    """采购订单"""
    STATUS_CHOICES = (
        (1, '待审核'),
        (2, '已审核'),
        (3, '执行中'),
        (4, '已完成'),
        (5, '已取消'),
        (6, '已中止'),
    )

    ORDER_TYPE_CHOICES = (
        ('standard', '标准采购'),
        ('contract', '合同采购'),
        ('urgent', '紧急采购'),
        ('blanket', '框架协议'),
    )

    code = models.CharField(max_length=50, unique=True, verbose_name='采购单号')
    order_type = models.CharField(
        max_length=20,
        choices=ORDER_TYPE_CHOICES,
        default='standard',
        verbose_name='订单类型')
    parent_framework = models.ForeignKey(
        'self', on_delete=models.PROTECT, null=True, blank=True,
        related_name='child_orders', verbose_name='框架主合同')
    trade_term = models.CharField(max_length=20, blank=True, verbose_name='贸易条款')
    supplier = models.ForeignKey(
        'contract.Supplier',
        on_delete=models.CASCADE,
        verbose_name='供应商')
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='收货仓库')
    total_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='订单金额')
    total_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='订单数量')
    received_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='已收货金额')
    received_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='已收货数量')
    order_date = models.DateField(verbose_name='订单日期')
    payment_due_date = models.DateField(
        null=True, blank=True, verbose_name='付款到期日')
    expected_date = models.DateField(
        null=True, blank=True, verbose_name='期望到货日期')
    actual_date = models.DateField(
        null=True, blank=True, verbose_name='实际到货日期')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    checker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='checked_purchase_orders',
        verbose_name='审核人')
    check_time = models.DateTimeField(
        null=True, blank=True, verbose_name='审核时间')
    creator = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_purchase_orders',
        verbose_name='创建人')
    contact_person = models.CharField(
        max_length=50, blank=True, verbose_name='联系人')
    contact_phone = models.CharField(
        max_length=50, blank=True, verbose_name='联系电话')
    delivery_address = models.CharField(
        max_length=500, blank=True, verbose_name='交货地址')
    payment_terms = models.CharField(
        max_length=100, blank=True, verbose_name='付款条件')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_purchase_order'
        verbose_name = '采购订单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return f"{self.code} - {self.supplier.name}"


class PurchaseOrderItem(models.Model):
    """采购订单明细"""
    purchase_order = models.ForeignKey(
        PurchaseOrder,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='采购订单')
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        verbose_name='物料')
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='采购数量')
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='单价')
    amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='金额')
    received_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='已收货数量')
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='实际成本')
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        verbose_name='税率')
    tax_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='税额')
    expected_date = models.DateField(
        null=True, blank=True, verbose_name='期望到货日期')
    actual_date = models.DateField(
        null=True, blank=True, verbose_name='实际到货日期')
    remark = models.TextField(blank=True, verbose_name='备注')

    class Meta:
        db_table = 'inventory_purchase_order_item'
        verbose_name = '采购订单明细'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"{self.purchase_order.code} - {self.item.code} - {self.quantity}"


class PurchasePriceHistory(models.Model):
    """采购价格历史"""
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        related_name='price_histories',
        verbose_name='物料')
    supplier = models.ForeignKey(
        'contract.Supplier',
        on_delete=models.CASCADE,
        verbose_name='供应商')
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='单价')
    min_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='最小订购量')
    effective_date = models.DateField(verbose_name='生效日期')
    expiry_date = models.DateField(null=True, blank=True, verbose_name='失效日期')
    is_active = models.BooleanField(default=True, verbose_name='是否有效')
    creator = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        verbose_name='创建人')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'inventory_purchase_price_history'
        verbose_name = '采购价格历史'
        verbose_name_plural = verbose_name
        ordering = ['-effective_date']

    def __str__(self):
        return f"{self.item.code} - {self.supplier.name} - {self.unit_price}"


class SalesOrder(models.Model):
    """销售订单"""
    STATUS_CHOICES = (
        (1, '待审核'),
        (2, '已审核'),
        (3, '已发货'),
        (4, '已完成'),
        (5, '已取消'),
        (6, '已退货'),
    )

    ORDER_TYPE_CHOICES = (
        ('standard', '标准销售'),
        ('contract', '合同销售'),
        ('urgent', '紧急订单'),
        ('blanket', '框架协议'),
    )

    code = models.CharField(max_length=50, unique=True, verbose_name='销售单号')
    order_type = models.CharField(
        max_length=20,
        choices=ORDER_TYPE_CHOICES,
        default='standard',
        verbose_name='订单类型')
    parent_framework = models.ForeignKey(
        'self', on_delete=models.PROTECT, null=True, blank=True,
        related_name='child_orders', verbose_name='集采主合同')
    trade_term = models.CharField(max_length=20, blank=True, verbose_name='贸易条款')
    customer = models.ForeignKey(
        'customer.Customer',
        on_delete=models.CASCADE,
        verbose_name='客户')
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='发货仓库')
    contract = models.ForeignKey(
        'contract.Contract',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='销售合同')
    total_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='订单金额')
    total_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='订单数量')
    shipped_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='已发货金额')
    shipped_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='已发货数量')
    order_date = models.DateField(verbose_name='订单日期')
    expected_date = models.DateField(
        null=True, blank=True, verbose_name='期望发货日期')
    actual_date = models.DateField(
        null=True, blank=True, verbose_name='实际发货日期')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    checker = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='checked_sales_orders',
        verbose_name='审核人')
    check_time = models.DateTimeField(
        null=True, blank=True, verbose_name='审核时间')
    creator = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_sales_orders',
        verbose_name='创建人')
    contact_person = models.CharField(
        max_length=50, blank=True, verbose_name='联系人')
    contact_phone = models.CharField(
        max_length=50, blank=True, verbose_name='联系电话')
    shipping_address = models.CharField(
        max_length=500, blank=True, verbose_name='收货地址')
    payment_terms = models.CharField(
        max_length=100, blank=True, verbose_name='付款条件')
    discount_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='折扣金额')
    tax_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='税额')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    crm_order = models.ForeignKey(
        'customer.CustomerOrder',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='inventory_orders',
        verbose_name='CRM订单关联',
    )

    class Meta:
        db_table = 'inventory_sales_order'
        verbose_name = '销售订单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return f"{self.code} - {self.customer.name}"


class SalesOrderItem(models.Model):
    """销售订单明细"""
    sales_order = models.ForeignKey(
        SalesOrder,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='销售订单')
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        verbose_name='物料')
    batch_number = models.CharField(
        max_length=50,
        blank=True,
        verbose_name='指定出库批次')
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='销售数量')
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        verbose_name='单价')
    amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='金额')
    shipped_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='已发货数量')
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='成本单价')
    cost_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='成本金额')
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        verbose_name='税率')
    tax_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name='税额')
    discount_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        verbose_name='折扣率')
    expected_date = models.DateField(
        null=True, blank=True, verbose_name='期望发货日期')
    actual_date = models.DateField(
        null=True, blank=True, verbose_name='实际发货日期')
    remark = models.TextField(blank=True, verbose_name='备注')

    class Meta:
        db_table = 'inventory_sales_order_item'
        verbose_name = '销售订单明细'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"{self.sales_order.code} - {self.item.code} - {self.quantity}"


class PurchaseFlowRecord(models.Model):
    """采购订单明细的可追溯流向记录。"""
    FLOW_TYPE_CHOICES = (
        ('delivery', '送货'),
        ('loss_normal', '正常损耗'),
        ('loss_abnormal', '异常损耗'),
        ('sample', '样品'),
        ('return', '退货'),
    )
    STATUS_CHOICES = (('open', '进行中'), ('closed', '已完成'))

    purchase_order_item = models.ForeignKey(
        PurchaseOrderItem, on_delete=models.PROTECT, related_name='flow_records',
        verbose_name='采购订单明细')
    flow_id = models.CharField(max_length=64, unique=True, verbose_name='流向ID')
    flow_type = models.CharField(max_length=20, choices=FLOW_TYPE_CHOICES, verbose_name='流向类型')
    quantity = models.DecimalField(max_digits=12, decimal_places=4, verbose_name='流向数量')
    receiver = models.CharField(max_length=255, blank=True, verbose_name='接收方')
    purpose = models.CharField(max_length=255, blank=True, verbose_name='用途/原因')
    return_stock_out = models.ForeignKey(
        StockOut, on_delete=models.PROTECT, null=True, blank=True,
        related_name='purchase_flow_records', verbose_name='关联退货单')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open', verbose_name='状态')
    handler = models.ForeignKey(
        Admin, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='handled_purchase_flows', verbose_name='处理人')
    handled_at = models.DateTimeField(null=True, blank=True, verbose_name='处理时间')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_purchase_flow_record'
        verbose_name = '采购流向记录'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='purchase_flow_quantity_positive'),
        ]


class CargoAllocation(models.Model):
    """销售明细与真实入库批次之间的配货关系。"""
    STATUS_CHOICES = (('active', '有效'), ('released', '已释放'))

    allocation_id = models.CharField(max_length=64, unique=True, verbose_name='配货ID')
    sales_order_item = models.ForeignKey(
        SalesOrderItem, on_delete=models.PROTECT, related_name='cargo_allocations',
        verbose_name='销售订单明细')
    stock_in_item = models.ForeignKey(
        StockInItem, on_delete=models.PROTECT, related_name='cargo_allocations',
        verbose_name='入库批次')
    quantity = models.DecimalField(max_digits=12, decimal_places=4, verbose_name='配货数量')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active', verbose_name='状态')
    allocated_at = models.DateTimeField(auto_now_add=True, verbose_name='配货时间')
    released_at = models.DateTimeField(null=True, blank=True, verbose_name='释放时间')
    note = models.TextField(blank=True, verbose_name='备注')

    class Meta:
        db_table = 'inventory_cargo_allocation'
        verbose_name = '订单货物配货'
        verbose_name_plural = verbose_name
        ordering = ['-allocated_at']
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='cargo_allocation_quantity_positive'),
        ]


class OverdueFulfillmentRequest(models.Model):
    STATUS_CHOICES = (
        ('pending', '待审批'), ('fulfilled', '已配货'),
        ('rejected', '已拒绝'), ('cancelled', '已撤回'),
    )

    sales_order_item = models.ForeignKey(
        SalesOrderItem, on_delete=models.PROTECT, related_name='overdue_fulfillment_requests', verbose_name='销售订单明细')
    stock_in_item = models.ForeignKey(
        StockInItem, on_delete=models.PROTECT, related_name='overdue_fulfillment_requests', verbose_name='入库批次')
    quantity = models.DecimalField(max_digits=12, decimal_places=4, verbose_name='申请配货数量')
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name='申请配货金额')
    applicant = models.ForeignKey(
        Admin, on_delete=models.PROTECT, related_name='overdue_fulfillment_requests', verbose_name='申请人')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    allocation = models.OneToOneField(
        CargoAllocation, on_delete=models.PROTECT, null=True, blank=True,
        related_name='overdue_fulfillment_request', verbose_name='配货记录')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='申请时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_overdue_fulfillment_request'
        verbose_name = '逾期客户配货申请'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='overdue_fulfillment_quantity_positive'),
        ]


class Shipment(models.Model):
    """运输任务，独立承载运输、清关和单证阶段状态。"""
    STATUS_CHOICES = (
        ('planned', '计划中'), ('in_transit', '运输中'), ('arrived', '已到达'),
        ('released', '已放行'), ('delivered', '已送达'), ('exception', '异常'), ('cancelled', '已取消'),
    )
    CUSTOMS_STATUS_CHOICES = (
        ('not_required', '无需清关'), ('pending', '待清关'), ('cleared', '已清关'), ('exception', '清关异常'),
    )
    DOCUMENT_STATUS_CHOICES = (('pending', '待补齐'), ('partial', '部分齐全'), ('complete', '已齐全'))

    code = models.CharField(max_length=64, unique=True, verbose_name='Shipment编号')
    sales_order = models.ForeignKey(
        SalesOrder, on_delete=models.PROTECT, related_name='shipments', verbose_name='销售订单')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='planned', verbose_name='主状态')
    transport_status = models.CharField(max_length=20, default='pending', verbose_name='运输状态')
    customs_status = models.CharField(
        max_length=20, choices=CUSTOMS_STATUS_CHOICES, default='not_required', verbose_name='清关状态')
    document_status = models.CharField(
        max_length=20, choices=DOCUMENT_STATUS_CHOICES, default='pending', verbose_name='单证状态')
    origin = models.CharField(max_length=255, blank=True, verbose_name='起运地')
    destination = models.CharField(max_length=255, blank=True, verbose_name='目的地')
    tracking_no = models.CharField(max_length=128, blank=True, verbose_name='运输/提单号')
    etd = models.DateField(null=True, blank=True, verbose_name='预计离港日')
    eta = models.DateField(null=True, blank=True, verbose_name='预计到达日')
    next_action = models.CharField(max_length=255, blank=True, verbose_name='下一步待办')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_shipment'
        verbose_name = '运输任务'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']


class ShipmentItem(models.Model):
    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name='items', verbose_name='运输任务')
    allocation = models.ForeignKey(
        CargoAllocation, on_delete=models.PROTECT, related_name='shipment_items', verbose_name='配货关系')
    quantity = models.DecimalField(max_digits=12, decimal_places=4, verbose_name='运输数量')

    class Meta:
        db_table = 'inventory_shipment_item'
        verbose_name = '运输任务明细'
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(fields=['shipment', 'allocation'], name='shipment_allocation_unique'),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='shipment_item_quantity_positive'),
        ]


class DeliveryNote(models.Model):
    """送货单，独立于仓库出库单承载客户签收和开票前置条件。"""
    STATUS_CHOICES = (
        ('draft', '草稿'), ('approved', '已审核'), ('delivered', '已送达'),
        ('exception', '异常'), ('cancelled', '已取消'),
    )
    INVOICE_STATUS_CHOICES = (('not_invoiced', '未开票'), ('partial', '部分开票'), ('invoiced', '已开票'))

    code = models.CharField(max_length=64, unique=True, verbose_name='送货单号')
    sales_order = models.ForeignKey(
        SalesOrder, on_delete=models.PROTECT, related_name='delivery_notes', verbose_name='销售订单')
    customer = models.ForeignKey(
        'customer.Customer', on_delete=models.PROTECT, related_name='delivery_notes', verbose_name='客户')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='状态')
    delivery_date = models.DateField(null=True, blank=True, verbose_name='送货日期')
    customer_receipt_file = models.FileField(
        upload_to='delivery_receipts/%Y/%m/', null=True, blank=True, verbose_name='客户收货确认')
    customer_receipt_date = models.DateField(null=True, blank=True, verbose_name='收货确认日期')
    total_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='销售金额')
    total_weight = models.DecimalField(max_digits=15, decimal_places=4, default=0, verbose_name='总重量')
    transport_fee = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='分摊运输费')
    invoice_status = models.CharField(
        max_length=20, choices=INVOICE_STATUS_CHOICES, default='not_invoiced', verbose_name='开票状态')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_delivery_note'
        verbose_name = '送货单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']


class DeliveryNoteItem(models.Model):
    delivery_note = models.ForeignKey(
        DeliveryNote, on_delete=models.CASCADE, related_name='items', verbose_name='送货单')
    allocation = models.ForeignKey(
        CargoAllocation, on_delete=models.PROTECT, related_name='delivery_items', verbose_name='配货关系')
    quantity = models.DecimalField(max_digits=12, decimal_places=4, verbose_name='送货数量')
    unit_price = models.DecimalField(max_digits=12, decimal_places=4, default=0, verbose_name='销售单价')
    amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='销售金额')
    weight = models.DecimalField(max_digits=15, decimal_places=4, default=0, verbose_name='重量')

    class Meta:
        db_table = 'inventory_delivery_note_item'
        verbose_name = '送货单明细'
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(fields=['delivery_note', 'allocation'], name='delivery_note_allocation_unique'),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='delivery_item_quantity_positive'),
        ]


class TransportFee(models.Model):
    """运输费用台账；费用必须通过分摊明细进入送货单。"""
    STATUS_CHOICES = (('draft', '草稿'), ('allocated', '已分摊'), ('confirmed', '已确认'))

    code = models.CharField(max_length=64, unique=True, verbose_name='费用单号')
    shipment = models.ForeignKey(
        Shipment, on_delete=models.PROTECT, null=True, blank=True, related_name='transport_fees', verbose_name='运输任务')
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name='费用金额')
    currency = models.CharField(max_length=10, default='CNY', verbose_name='币种')
    route = models.CharField(max_length=255, blank=True, verbose_name='路线')
    total_weight = models.DecimalField(max_digits=15, decimal_places=4, default=0, verbose_name='计费重量')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='状态')
    source_reference = models.CharField(max_length=255, blank=True, verbose_name='来源凭证')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_transport_fee'
        verbose_name = '运输费用'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='transport_fee_amount_positive'),
        ]


class TransportFeeAllocation(models.Model):
    fee = models.ForeignKey(TransportFee, on_delete=models.PROTECT, related_name='allocations', verbose_name='运输费用')
    delivery_note = models.ForeignKey(
        DeliveryNote, on_delete=models.PROTECT, related_name='transport_fee_allocations', verbose_name='送货单')
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name='分摊金额')
    weight = models.DecimalField(max_digits=15, decimal_places=4, verbose_name='分摊重量')
    ratio = models.DecimalField(max_digits=8, decimal_places=6, verbose_name='分摊比例')
    manual_adjustment = models.BooleanField(default=False, verbose_name='人工调整')

    class Meta:
        db_table = 'inventory_transport_fee_allocation'
        verbose_name = '运输费分摊'
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(fields=['fee', 'delivery_note'], name='transport_fee_delivery_unique'),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name='transport_fee_allocation_nonnegative'),
        ]


class WarehouseFeeRule(models.Model):
    """仓库/港口免堆期及阶梯收费标准。"""
    FEE_TYPE_CHOICES = (
        ('storage', '仓储费'),
        ('stacking', '堆存费'),
        ('pickup_delivery', '自提转配送费'),
    )

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='fee_rules', verbose_name='仓库/港口')
    fee_type = models.CharField(max_length=30, choices=FEE_TYPE_CHOICES, verbose_name='费用类型')
    free_days = models.PositiveIntegerField(default=0, verbose_name='免收天数')
    unit_price = models.DecimalField(max_digits=15, decimal_places=4, verbose_name='超期单价')
    effective_from = models.DateField(verbose_name='生效日期')
    effective_to = models.DateField(null=True, blank=True, verbose_name='失效日期')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    remark = models.CharField(max_length=255, blank=True, verbose_name='备注')

    class Meta:
        db_table = 'inventory_warehouse_fee_rule'
        ordering = ['warehouse_id', 'fee_type', '-effective_from']
        constraints = [models.CheckConstraint(condition=models.Q(unit_price__gte=0), name='warehouse_fee_rule_price_nonnegative')]


class LogisticsChargeBill(models.Model):
    """按实际到货/提货数据生成的仓储及配送结算账单。"""
    STATUS_CHOICES = (('draft', '草稿'), ('pending', '待确认'), ('confirmed', '已确认'), ('exception', '异常'), ('closed', '已结清'))

    code = models.CharField(max_length=64, unique=True, verbose_name='账单号')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='charge_bills', verbose_name='仓库/港口')
    customer = models.ForeignKey('customer.Customer', on_delete=models.PROTECT, null=True, blank=True, related_name='logistics_charge_bills', verbose_name='客户')
    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, null=True, blank=True, related_name='logistics_charge_bills', verbose_name='销售订单')
    delivery_note = models.ForeignKey(DeliveryNote, on_delete=models.PROTECT, null=True, blank=True, related_name='logistics_charge_bills', verbose_name='送货单')
    fee_type = models.CharField(max_length=30, choices=WarehouseFeeRule.FEE_TYPE_CHOICES, verbose_name='费用类型')
    period_start = models.DateField(verbose_name='计费开始')
    period_end = models.DateField(verbose_name='计费结束')
    quantity = models.DecimalField(max_digits=15, decimal_places=4, default=0, verbose_name='计费数量')
    billable_days = models.PositiveIntegerField(default=0, verbose_name='计费天数')
    unit_price = models.DecimalField(max_digits=15, decimal_places=4, default=0, verbose_name='单价')
    amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='金额')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    exception_reason = models.CharField(max_length=255, blank=True, verbose_name='异常原因')
    created_by = models.ForeignKey(Admin, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_logistics_charge_bills', verbose_name='创建人')
    confirmed_by = models.ForeignKey(Admin, on_delete=models.SET_NULL, null=True, blank=True, related_name='confirmed_logistics_charge_bills', verbose_name='确认人')
    confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name='确认时间')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_logistics_charge_bill'
        ordering = ['-create_time']
        constraints = [
            models.CheckConstraint(condition=models.Q(period_end__gte=models.F('period_start')), name='charge_bill_period_valid'),
            models.CheckConstraint(condition=models.Q(quantity__gte=0) & models.Q(amount__gte=0), name='charge_bill_amount_nonnegative'),
        ]


class DeliveryNoteFee(models.Model):
    """Imported supplier fee row linked to a delivery note after review."""
    FEE_TYPE_CHOICES = (
        ('storage', '仓储费'), ('transport', '运输费'),
        ('port_construction', '港建费'), ('sea_freight', '海运费'),
        ('customs', '报关费'), ('other', '其他'),
    )
    STATUS_CHOICES = (('pending', '待确认'), ('exception', '需处理'), ('confirmed', '已确认'))

    import_hash = models.CharField(max_length=64, verbose_name='导入文件摘要')
    source_row = models.PositiveIntegerField(verbose_name='来源行号')
    source_file = models.CharField(max_length=255, blank=True, verbose_name='来源文件')
    raw_delivery_note_code = models.CharField(max_length=100, blank=True, verbose_name='原始送货单编码')
    raw_fee_name = models.CharField(max_length=100, blank=True, verbose_name='原始费用项目')
    raw_amount = models.CharField(max_length=100, blank=True, verbose_name='原始金额')
    delivery_note = models.ForeignKey(
        DeliveryNote, on_delete=models.PROTECT, null=True, blank=True,
        related_name='imported_fees', verbose_name='送货单')
    fee_type = models.CharField(max_length=30, choices=FEE_TYPE_CHOICES, blank=True, verbose_name='费用类型')
    amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True, verbose_name='金额')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    exception_reason = models.CharField(max_length=255, blank=True, verbose_name='待处理原因')
    created_by = models.ForeignKey(
        Admin, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='imported_delivery_note_fees', verbose_name='导入人')
    confirmed_by = models.ForeignKey(
        Admin, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='confirmed_delivery_note_fees', verbose_name='确认人')
    confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name='确认时间')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_delivery_note_fee'
        ordering = ['-create_time', 'source_row']
        constraints = [
            models.UniqueConstraint(fields=['import_hash', 'source_row'], name='delivery_note_fee_import_row_unique'),
            models.CheckConstraint(condition=models.Q(amount__isnull=True) | models.Q(amount__gt=0), name='delivery_note_fee_amount_positive'),
        ]


class FrameworkSettlement(models.Model):
    """框架采购月底结算，单价由付款金额和实际数量反算。"""
    STATUS_CHOICES = (('draft', '草稿'), ('pending', '待审批'), ('approved', '已审批'), ('rejected', '已驳回'))

    code = models.CharField(max_length=64, unique=True, verbose_name='结算单号')
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name='framework_settlements', verbose_name='框架采购单')
    settlement_date = models.DateField(verbose_name='结算日期')
    actual_quantity = models.DecimalField(max_digits=15, decimal_places=4, verbose_name='实际结算数量')
    payment_amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name='已付款金额')
    market_unit_price = models.DecimalField(max_digits=15, decimal_places=4, verbose_name='结算市场单价')
    derived_unit_price = models.DecimalField(max_digits=15, decimal_places=4, default=0, editable=False, verbose_name='反算单价')
    difference_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, editable=False, verbose_name='本次差价')
    carry_forward_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, editable=False, verbose_name='结转差额')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    created_by = models.ForeignKey(Admin, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_framework_settlements', verbose_name='创建人')
    approved_by = models.ForeignKey(Admin, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_framework_settlements', verbose_name='审批人')
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name='审批时间')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'inventory_framework_settlement'
        ordering = ['-settlement_date', '-id']
        constraints = [
            models.CheckConstraint(condition=models.Q(actual_quantity__gt=0), name='framework_settlement_quantity_positive'),
            models.CheckConstraint(condition=models.Q(payment_amount__gte=0), name='framework_settlement_payment_nonnegative'),
        ]


class ContractDeposit(models.Model):
    """合同保证金及按执行比例触发的退还记录。"""
    STATUS_CHOICES = (('held', '持有中'), ('partially_released', '部分退还'), ('released', '已退还'))

    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name='deposits', verbose_name='采购订单')
    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, null=True, blank=True, related_name='deposits', verbose_name='销售订单')
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name='保证金金额')
    release_ratio = models.DecimalField(max_digits=5, decimal_places=2, default=20, verbose_name='触发退还比例')
    released_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='已退还金额')
    execution_ratio = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name='当前执行比例')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='held', verbose_name='状态')
    last_released_at = models.DateTimeField(null=True, blank=True, verbose_name='上次退还时间')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'inventory_contract_deposit'
        constraints = [
            models.CheckConstraint(condition=(models.Q(purchase_order__isnull=False) | models.Q(sales_order__isnull=False)), name='deposit_has_order'),
            models.CheckConstraint(condition=models.Q(amount__gte=0) & models.Q(released_amount__gte=0), name='deposit_amount_nonnegative'),
        ]


class QualityClaim(models.Model):
    """质量异常、短溢和赔付统一以独立事件记录，避免污染订单主状态。"""
    TYPE_CHOICES = (('quality', '质量异常'), ('shortage', '短少'), ('overage', '溢货'), ('compensation', '赔付'))
    STATUS_CHOICES = (('open', '待处理'), ('approved', '已批准'), ('settled', '已结算'), ('rejected', '已驳回'))

    code = models.CharField(max_length=64, unique=True, verbose_name='索赔单号')
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name='quality_claims', verbose_name='采购订单')
    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, null=True, blank=True, related_name='quality_claims', verbose_name='销售订单')
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, verbose_name='物料')
    claim_type = models.CharField(max_length=20, choices=TYPE_CHOICES, verbose_name='异常类型')
    quantity = models.DecimalField(max_digits=15, decimal_places=4, default=0, verbose_name='异常数量')
    amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='索赔/赔付金额')
    description = models.TextField(verbose_name='异常描述')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open', verbose_name='状态')
    handler = models.ForeignKey(Admin, on_delete=models.SET_NULL, null=True, blank=True, related_name='handled_quality_claims', verbose_name='处理人')
    resolved_at = models.DateTimeField(null=True, blank=True, verbose_name='处理时间')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'inventory_quality_claim'
        ordering = ['-create_time']
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gte=0) & models.Q(amount__gte=0), name='quality_claim_amount_nonnegative')]


class CargoLoan(models.Model):
    """借货记录，独立跟踪应还数量和到期日。"""
    STATUS_CHOICES = (('open', '借出中'), ('partial', '部分归还'), ('returned', '已归还'), ('overdue', '已逾期'))

    code = models.CharField(max_length=64, unique=True, verbose_name='借货单号')
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, verbose_name='物料')
    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, null=True, blank=True, related_name='cargo_loans', verbose_name='关联销售订单')
    borrower = models.CharField(max_length=255, verbose_name='借货方')
    quantity = models.DecimalField(max_digits=15, decimal_places=4, verbose_name='借出数量')
    returned_quantity = models.DecimalField(max_digits=15, decimal_places=4, default=0, verbose_name='已归还数量')
    due_date = models.DateField(verbose_name='应还日期')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open', verbose_name='状态')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'inventory_cargo_loan'
        ordering = ['-create_time']
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0) & models.Q(returned_quantity__gte=0), name='cargo_loan_quantity_valid')]


class CargoRepurchase(models.Model):
    """原销售订单下的回购事项，不重新创建完整采购流程。"""
    STATUS_CHOICES = (('draft', '草稿'), ('pending', '待审批'), ('approved', '已批准'), ('settled', '已结算'), ('rejected', '已驳回'))

    code = models.CharField(max_length=64, unique=True, verbose_name='回购单号')
    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, related_name='repurchases', verbose_name='原销售订单')
    customer = models.ForeignKey('customer.Customer', on_delete=models.PROTECT, related_name='cargo_repurchases', verbose_name='原客户')
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, verbose_name='物料')
    quantity = models.DecimalField(max_digits=15, decimal_places=4, verbose_name='回购数量')
    original_unit_price = models.DecimalField(max_digits=15, decimal_places=4, verbose_name='原销售单价')
    repurchase_unit_price = models.DecimalField(max_digits=15, decimal_places=4, verbose_name='回购单价')
    difference_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, editable=False, verbose_name='差价')
    balance_entry_id = models.PositiveBigIntegerField(null=True, blank=True, editable=False, verbose_name='余额流水ID')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    remark = models.TextField(blank=True, verbose_name='备注')
    created_by = models.ForeignKey(Admin, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_cargo_repurchases', verbose_name='创建人')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_cargo_repurchase'
        ordering = ['-create_time']
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name='cargo_repurchase_quantity_positive')]


class CargoStatusEvent(models.Model):
    """货物阶段事件；异常和下一步待办不再挤进主状态字段。"""
    DOMAIN_CHOICES = (
        ('procurement', '采购'), ('fulfillment', '配货'), ('transport', '运输'),
        ('customs', '清关'), ('document', '单证'), ('finance', '财务'), ('delivery', '送货'),
    )

    sales_order = models.ForeignKey(
        SalesOrder, on_delete=models.PROTECT, related_name='cargo_events', verbose_name='销售订单')
    sales_order_item = models.ForeignKey(
        SalesOrderItem, on_delete=models.PROTECT, null=True, blank=True,
        related_name='cargo_events', verbose_name='销售订单明细')
    shipment = models.ForeignKey(
        Shipment, on_delete=models.PROTECT, null=True, blank=True,
        related_name='status_events', verbose_name='运输任务')
    delivery_note = models.ForeignKey(
        DeliveryNote, on_delete=models.PROTECT, null=True, blank=True,
        related_name='status_events', verbose_name='送货单')
    domain = models.CharField(max_length=20, choices=DOMAIN_CHOICES, verbose_name='业务阶段')
    event_type = models.CharField(max_length=64, verbose_name='事件类型')
    status = models.CharField(max_length=64, verbose_name='阶段状态')
    occurred_at = models.DateTimeField(auto_now_add=True, verbose_name='发生时间')
    actor = models.ForeignKey(
        Admin, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='cargo_status_events', verbose_name='操作人')
    next_action = models.CharField(max_length=255, blank=True, verbose_name='下一步待办')
    is_exception = models.BooleanField(default=False, verbose_name='是否异常')
    note = models.TextField(blank=True, verbose_name='说明')

    class Meta:
        db_table = 'inventory_cargo_status_event'
        verbose_name = '货物状态事件'
        verbose_name_plural = verbose_name
        ordering = ['-occurred_at']


class CargoInsuranceTask(models.Model):
    """采购或销售贸易条款触发的保险待办。"""
    STATUS_CHOICES = (('pending', '待投保'), ('submitted', '待确认'), ('completed', '已完成'), ('rejected', '已退回'))
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True,
        related_name='insurance_tasks', verbose_name='采购订单')
    sales_order = models.ForeignKey(
        SalesOrder, on_delete=models.PROTECT, null=True, blank=True,
        related_name='insurance_tasks', verbose_name='销售订单')
    trade_term = models.CharField(max_length=20, verbose_name='触发条款')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    approval_status = models.CharField(
        max_length=20,
        choices=(('not_required', '无需审批'), ('pending', '待审批'), ('approved', '已审批'), ('rejected', '已驳回')),
        default='not_required', verbose_name='审批状态')
    coverage_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='投保金额')
    requested_by = models.ForeignKey(
        Admin, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='requested_cargo_insurance_tasks', verbose_name='申请人')
    approved_by = models.ForeignKey(
        Admin, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='approved_cargo_insurance_tasks', verbose_name='审批人')
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name='审批时间')
    policy_reference = models.CharField(max_length=255, blank=True, verbose_name='保单号/附件')
    assignee = models.ForeignKey(
        Admin, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assigned_cargo_insurance_tasks', verbose_name='负责人')
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name='完成时间')
    remark = models.TextField(blank=True, verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'inventory_cargo_insurance_task'
        verbose_name = '货运保险待办'
        verbose_name_plural = verbose_name
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(purchase_order__isnull=False) | models.Q(sales_order__isnull=False)),
                name='insurance_task_has_order',
            ),
        ]


class InventoryAlert(models.Model):
    """库存预警"""
    ALERT_TYPE_CHOICES = (
        ('low_stock', '低库存预警'),
        ('over_stock', '超库存预警'),
        ('expiring', '过期预警'),
        ('storage_overdue', '仓储超期预警'),
        ('slow_moving', '呆滞料预警'),
        ('reorder', '再订货预警'),
    )

    STATUS_CHOICES = (
        (1, '未处理'),
        (2, '已处理'),
        (3, '已忽略'),
    )

    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        related_name='alerts',
        verbose_name='物料')
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name='alerts',
        verbose_name='仓库')
    batch_number = models.CharField(max_length=50, blank=True, verbose_name='批次号')
    expiry_date = models.DateField(null=True, blank=True, verbose_name='到期日期')
    alert_type = models.CharField(
        max_length=20,
        choices=ALERT_TYPE_CHOICES,
        verbose_name='预警类型')
    current_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='当前数量')
    threshold_value = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        verbose_name='阈值')
    message = models.TextField(verbose_name='预警信息')
    status = models.IntegerField(
        choices=STATUS_CHOICES,
        default=1,
        verbose_name='状态')
    handler = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='处理人')
    handle_time = models.DateTimeField(
        null=True, blank=True, verbose_name='处理时间')
    handle_remark = models.TextField(blank=True, verbose_name='处理备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'inventory_alert'
        verbose_name = '库存预警'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return f"{self.item.code} - {self.get_alert_type_display()}"


class InventoryReport(models.Model):
    """库存报表"""
    REPORT_TYPE_CHOICES = (
        ('summary', '库存汇总报表'),
        ('transaction', '库存变动明细报表'),
        ('turnover', '库存周转报表'),
        ('valuation', '库存价值报表'),
        ('age', '库龄分析报表'),
        ('movement', '出入库统计报表'),
    )

    report_type = models.CharField(
        max_length=20,
        choices=REPORT_TYPE_CHOICES,
        verbose_name='报表类型')
    report_name = models.CharField(max_length=100, verbose_name='报表名称')
    report_params = models.JSONField(default=dict, verbose_name='报表参数')
    report_data = models.JSONField(default=dict, verbose_name='报表数据')
    file_path = models.CharField(
        max_length=500,
        blank=True,
        verbose_name='文件路径')
    creator = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        verbose_name='创建人')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'inventory_report'
        verbose_name = '库存报表'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return f"{self.report_name} - {self.create_time}"
