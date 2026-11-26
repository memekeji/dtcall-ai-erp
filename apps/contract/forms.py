from django import forms
from django.contrib.auth import get_user_model
from .models import (
    Contract,
    Product,
    ContractCategory,
    ProductCategory,
    ServiceCategory,
    Service,
    Supplier,
    PurchaseCategory,
    PurchaseItem,
    SupplierFrameworkContract,
    generate_basic_data_code)

User = get_user_model()


class SupplierFrameworkContractForm(forms.ModelForm):
    file = forms.FileField(label='合同文件', required=False)
    content = forms.CharField(label='协议正文', required=False, widget=forms.Textarea(attrs={'class': 'layui-textarea', 'rows': 12}))
    change_notes = forms.CharField(label='修改说明', max_length=2000, widget=forms.Textarea(attrs={'class': 'layui-textarea', 'rows': 3}))
    class Meta:
        model = SupplierFrameworkContract
        fields = ['supplier', 'contract_type', 'name', 'start_date', 'end_date']
        widgets = {
            'supplier': forms.Select(attrs={'class': 'layui-input'}),
            'contract_type': forms.Select(attrs={'class': 'layui-input'}),
            'name': forms.TextInput(attrs={'class': 'layui-input'}),
            'start_date': forms.DateInput(attrs={'class': 'layui-input', 'type': 'date'}, format='%Y-%m-%d'),
            'end_date': forms.DateInput(attrs={'class': 'layui-input', 'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['supplier'].queryset = Supplier.objects.filter(is_active=True).order_by('name')
        self.fields['start_date'].input_formats = ['%Y-%m-%d']
        self.fields['end_date'].input_formats = ['%Y-%m-%d']
        self.fields['start_date'].required = True
        self.fields['end_date'].required = True

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('file') and not cleaned.get('content'):
            self.add_error('file', '请上传合同文件或填写协议正文')
        if cleaned.get('start_date') and cleaned.get('end_date') and cleaned['end_date'] < cleaned['start_date']:
            self.add_error('end_date', '到期日期不能早于生效日期')
        return cleaned

    def clean_file(self):
        return clean_framework_upload(self.cleaned_data.get('file'))


def clean_framework_upload(upload):
    if upload:
        if upload.size > 20 * 1024 * 1024:
            raise forms.ValidationError('合同文件不能超过20MB')
        if upload.name.rsplit('.', 1)[-1].lower() not in {'pdf', 'docx', 'txt', 'jpg', 'jpeg', 'png'}:
            raise forms.ValidationError('合同文件仅支持 PDF、DOCX、TXT、JPG 和 PNG')
    return upload


class SupplierFrameworkRevisionForm(forms.Form):
    file = forms.FileField(label='修订文件', required=False)
    content = forms.CharField(label='修订正文', required=False, widget=forms.Textarea(attrs={'class': 'layui-textarea', 'rows': 12}))
    change_notes = forms.CharField(label='修改说明', max_length=2000, widget=forms.Textarea(attrs={'class': 'layui-textarea', 'rows': 3}))

    def clean_file(self):
        return clean_framework_upload(self.cleaned_data.get('file'))

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('file') and not cleaned.get('content'):
            raise forms.ValidationError('请上传修订文件或填写修订正文')
        return cleaned


def _active_queryset(model, current_id=None):
    queryset = model.objects.all()
    if hasattr(model, 'is_active'):
        queryset = queryset.filter(is_active=True)
    elif hasattr(model, 'delete_time'):
        if model.__name__ == 'ContractCate':
            queryset = queryset.filter(delete_time=0, status=1)
        elif model.__name__ == 'ProductCate':
            queryset = queryset.filter(delete_time__isnull=True, status=1)
        elif model.__name__ == 'Contract':
            queryset = queryset.filter(delete_time=0)
        else:
            queryset = queryset.filter(delete_time__isnull=True)
    if current_id:
        queryset = queryset | model.objects.filter(id=current_id)
    return queryset.distinct()


class ContractCategoryForm(forms.ModelForm):
    class Meta:
        model = ContractCategory
        fields = [
            'name',
            'code',
            'parent',
            'description',
            'template_path',
            'sort_order',
            'is_active']
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '请输入分类名称'}),
            'code': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '自动生成，可修改'}),
            'parent': forms.Select(
                attrs={
                    'class': 'layui-input'}),
            'description': forms.Textarea(
                attrs={
                    'class': 'layui-textarea',
                    'placeholder': '请输入分类描述',
                    'rows': 3}),
            'template_path': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '合同模板路径'}),
            'sort_order': forms.NumberInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '排序号'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current_parent_id = self.instance.parent_id if self.instance and self.instance.pk else None
        self.fields['parent'].queryset = _active_queryset(ContractCategory, current_parent_id)
        self.fields['parent'].empty_label = "无上级分类"


class ProductCategoryForm(forms.ModelForm):
    class Meta:
        model = ProductCategory
        fields = [
            'name',
            'code',
            'parent',
            'description',
            'sort_order',
            'is_active']
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '请输入分类名称'}),
            'code': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '自动生成，可修改'}),
            'parent': forms.Select(
                attrs={
                    'class': 'layui-input'}),
            'description': forms.Textarea(
                attrs={
                    'class': 'layui-textarea',
                    'placeholder': '请输入分类描述',
                    'rows': 3}),
            'sort_order': forms.NumberInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '排序号'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The server generates a code when this optional input is left blank.
        self.fields['code'].required = False
        current_parent_id = self.instance.parent_id if self.instance and self.instance.pk else None
        self.fields['parent'].queryset = _active_queryset(ProductCategory, current_parent_id)
        self.fields['parent'].empty_label = "无上级分类"


class ServiceCategoryForm(forms.ModelForm):
    class Meta:
        model = ServiceCategory
        fields = [
            'name',
            'code',
            'parent',
            'description',
            'sort_order',
            'is_active']
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '请输入分类名称'}),
            'code': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '自动生成，可修改'}),
            'parent': forms.Select(
                attrs={
                    'class': 'layui-input'}),
            'description': forms.Textarea(
                attrs={
                    'class': 'layui-textarea',
                    'placeholder': '请输入分类描述',
                    'rows': 3}),
            'sort_order': forms.NumberInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '排序号'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current_parent_id = self.instance.parent_id if self.instance and self.instance.pk else None
        self.fields['parent'].queryset = _active_queryset(ServiceCategory, current_parent_id)
        self.fields['parent'].empty_label = "无上级分类"


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = [
            'name',
            'code',
            'category',
            'unit',
            'price',
            'duration',
            'description',
            'requirements',
            'is_active']
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '请输入服务名称'}),
            'code': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '自动生成，可修改'}),
            'category': forms.Select(
                attrs={
                    'class': 'layui-input'}),
            'unit': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '计量单位'}),
            'price': forms.NumberInput(
                attrs={
                    'class': 'layui-input',
                    'step': '0.01',
                    'placeholder': '服务价格'}),
            'duration': forms.NumberInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '服务周期(天)'}),
            'description': forms.Textarea(
                attrs={
                    'class': 'layui-textarea',
                    'placeholder': '请输入服务描述',
                    'rows': 3}),
            'requirements': forms.Textarea(
                attrs={
                    'class': 'layui-textarea',
                    'placeholder': '请输入服务要求',
                    'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].required = False
        if not self.is_bound and not self.instance.pk:
            self.initial.setdefault('code', generate_basic_data_code('SV'))
        current_category_id = self.instance.category_id if self.instance and self.instance.pk else None
        self.fields['category'].queryset = _active_queryset(ServiceCategory, current_category_id)
        self.fields['category'].empty_label = "请选择服务分类"


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = [
            'name',
            'code',
            'contact_person',
            'contact_phone',
            'contact_email',
            'address',
            'tax_number',
            'bank_account',
            'bank_name',
            'license_file',
            'payment_method',
            'preferred_logistics',
            'preferred_routes',
            'credit_level',
            'business_scope',
            'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入供应商名称'}),
            'code': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '自动生成，可修改'}),
            'contact_person': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入联系人'}),
            'contact_phone': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入联系电话'}),
            'contact_email': forms.EmailInput(attrs={'class': 'layui-input', 'placeholder': '请输入联系邮箱'}),
            'address': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入地址'}),
            'tax_number': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入税号'}),
            'bank_account': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入银行账号'}),
            'bank_name': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入开户银行'}),
            'license_file': forms.ClearableFileInput(attrs={'class': 'layui-input', 'accept': '.pdf,.jpg,.jpeg,.png'}),
            'payment_method': forms.Textarea(attrs={'class': 'layui-textarea', 'placeholder': '请输入付款方式', 'rows': 2}),
            'preferred_logistics': forms.Textarea(attrs={'class': 'layui-textarea', 'placeholder': '如海运、汽运、仓储等', 'rows': 2}),
            'preferred_routes': forms.Textarea(attrs={'class': 'layui-textarea', 'placeholder': '请输入优势物流线路', 'rows': 2}),
            'credit_level': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '信用等级'}),
            'business_scope': forms.Textarea(attrs={'class': 'layui-textarea', 'placeholder': '请输入经营范围', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].required = False
        self.fields['license_file'].required = not bool(self.instance.pk)
        for field_name in ('payment_method', 'preferred_logistics', 'preferred_routes'):
            self.fields[field_name].required = not bool(self.instance.pk)
        if not self.is_bound and not self.instance.pk:
            self.initial.setdefault('code', generate_basic_data_code('SUP'))


class PurchaseCategoryForm(forms.ModelForm):
    class Meta:
        model = PurchaseCategory
        fields = [
            'name',
            'code',
            'parent',
            'description',
            'sort_order',
            'is_active']
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '请输入分类名称'}),
            'code': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '自动生成，可修改'}),
            'parent': forms.Select(
                attrs={
                    'class': 'layui-input'}),
            'description': forms.Textarea(
                attrs={
                    'class': 'layui-textarea',
                    'placeholder': '请输入分类描述',
                    'rows': 3}),
            'sort_order': forms.NumberInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '排序号'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].required = False
        if not self.is_bound and not self.instance.pk:
            self.initial.setdefault('code', generate_basic_data_code('PURC-CAT'))
        current_parent_id = self.instance.parent_id if self.instance and self.instance.pk else None
        self.fields['parent'].queryset = _active_queryset(PurchaseCategory, current_parent_id)
        self.fields['parent'].empty_label = "无上级分类"


class PurchaseItemForm(forms.ModelForm):
    class Meta:
        model = PurchaseItem
        fields = [
            'name',
            'code',
            'category',
            'specification',
            'unit',
            'reference_price',
            'supplier',
            'description',
            'is_active']
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '请输入采购品名称'}),
            'code': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '自动生成，可修改'}),
            'category': forms.Select(
                attrs={
                    'class': 'layui-input'}),
            'specification': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '请输入规格型号'}),
            'unit': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '计量单位'}),
            'reference_price': forms.NumberInput(
                attrs={
                    'class': 'layui-input',
                    'step': '0.01',
                    'placeholder': '参考价格'}),
            'supplier': forms.Select(
                attrs={
                    'class': 'layui-input'}),
            'description': forms.Textarea(
                attrs={
                    'class': 'layui-textarea',
                    'placeholder': '请输入采购品描述',
                    'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].required = False
        if not self.is_bound and not self.instance.pk:
            self.initial.setdefault('code', generate_basic_data_code('PURC-ITEM'))
        current_category_id = self.instance.category_id if self.instance and self.instance.pk else None
        current_supplier_id = self.instance.supplier_id if self.instance and self.instance.pk else None
        self.fields['category'].queryset = _active_queryset(PurchaseCategory, current_category_id)
        self.fields['category'].empty_label = "请选择采购分类"
        self.fields['supplier'].queryset = _active_queryset(Supplier, current_supplier_id)
        self.fields['supplier'].empty_label = "请选择供应商"


class ContractForm(forms.ModelForm):
    class Meta:
        model = Contract
        fields = [
            'code',
            'name',
            'cate_id',
            'types',
            'subject_id',
            'customer_id',
            'customer',
            'contact_name',
            'contact_mobile',
            'contact_address',
            'start_time',
            'end_time',
            'admin_id',
            'prepared_uid',
            'sign_uid',
            'keeper_uid',
            'share_ids',
            'file_ids',
            'sign_time',
            'did',
            'cost',
            'content',
            'is_tax',
            'tax',
            'stop_uid',
            'stop_time',
            'stop_remark',
            'void_uid',
            'void_time',
            'void_remark',
            'archive_uid',
            'archive_time',
            'remark',
            'check_status',
            'check_flow_id',
            'check_step_sort',
            'check_uids',
            'check_last_uid',
            'check_history_uids',
            'check_copy_uids',
            'check_time']
        widgets = {
            'code': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入合同编号'}),
            'name': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '请输入合同名称'}),
            'cate_id': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '分类ID'}),
            'types': forms.Select(attrs={'class': 'layui-input'}),
            'subject_id': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '签约主体'}),
            'customer_id': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '客户ID'}),
            'customer': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '客户名称'}),
            'contact_name': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '客户代表'}),
            'contact_mobile': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '客户电话'}),
            'contact_address': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '客户地址'}),
            'start_time': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '开始时间'}),
            'end_time': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '结束时间'}),
            'admin_id': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '创建人ID'}),
            'prepared_uid': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '制定人ID'}),
            'sign_uid': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '签订人ID'}),
            'keeper_uid': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '保管人ID'}),
            'share_ids': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '共享人员ID'}),
            'file_ids': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '附件ID'}),
            'sign_time': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '签订时间'}),
            'did': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '部门ID'}),
            'cost': forms.NumberInput(attrs={'class': 'layui-input', 'step': '0.01', 'placeholder': '合同金额'}),
            'content': forms.Textarea(attrs={'class': 'layui-textarea', 'placeholder': '合同内容', 'rows': 6}),
            'is_tax': forms.Select(attrs={'class': 'layui-input'}),
            'tax': forms.NumberInput(attrs={'class': 'layui-input', 'step': '0.01', 'placeholder': '税点'}),
            'stop_uid': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '中止人ID'}),
            'stop_time': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '中止时间'}),
            'stop_remark': forms.Textarea(attrs={'class': 'layui-textarea', 'placeholder': '中止备注', 'rows': 3}),
            'void_uid': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '作废人ID'}),
            'void_time': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '作废时间'}),
            'void_remark': forms.Textarea(attrs={'class': 'layui-textarea', 'placeholder': '作废备注', 'rows': 3}),
            'archive_uid': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '归档人ID'}),
            'archive_time': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '归档时间'}),
            'remark': forms.Textarea(attrs={'class': 'layui-textarea', 'placeholder': '备注信息', 'rows': 3}),
            'check_status': forms.Select(attrs={'class': 'layui-input'}),
            'check_flow_id': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '审核流程ID'}),
            'check_step_sort': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '当前审批步骤'}),
            'check_uids': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '当前审批人ID'}),
            'check_last_uid': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '上一审批人'}),
            'check_history_uids': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '历史审批人ID'}),
            'check_copy_uids': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '抄送人ID'}),
            'check_time': forms.NumberInput(attrs={'class': 'layui-input', 'placeholder': '审核通过时间'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            'name', 'code', 'category', 'specs', 'unit',
            'price', 'remark'
        ]
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '请输入产品名称'}),
            'code': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '自动生成，可修改'}),
            'category': forms.Select(
                attrs={
                    'class': 'layui-input'}),
            'specs': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '产品规格'}),
            'unit': forms.TextInput(
                attrs={
                    'class': 'layui-input',
                    'placeholder': '计量单位'}),
            'price': forms.NumberInput(
                attrs={
                    'class': 'layui-input',
                    'step': '0.01',
                    'placeholder': '销售价格'}),
            'remark': forms.Textarea(
                attrs={
                    'class': 'layui-textarea',
                    'placeholder': '产品描述',
                    'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].required = False
        current_category_id = self.instance.category_id if self.instance and self.instance.pk else None
        self.fields['category'].queryset = _active_queryset(
            ProductCategory, current_category_id
        ).order_by('sort_order', 'name')

    def clean_code(self):
        code = (self.cleaned_data.get('code') or '').strip()
        if code and Product.objects.exclude(pk=self.instance.pk).filter(code=code).exists():
            raise forms.ValidationError('该产品编码已存在，请使用其他编码。')
        return code
