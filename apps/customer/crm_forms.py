from django import forms

from apps.crm.models import Lead, Quote


class LeadForm(forms.ModelForm):
    score = forms.IntegerField(
        label='评分',
        min_value=0,
        max_value=100,
        initial=0,
        widget=forms.NumberInput(attrs={
            'class': 'layui-input',
            'min': 0,
            'max': 100,
            'placeholder': '0-100',
        }),
    )

    class Meta:
        model = Lead
        fields = [
            'company_name', 'contact_name', 'position', 'phone', 'email',
            'source', 'source_detail', 'industry', 'company_size',
            'product_interest', 'score', 'next_follow_at',
        ]
        widgets = {
            'company_name': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '企业全称'}),
            'contact_name': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '联系人姓名'}),
            'position': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '职位'}),
            'phone': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '联系电话'}),
            'email': forms.EmailInput(attrs={'class': 'layui-input', 'placeholder': '电子邮箱'}),
            'source': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '官网、展会、转介绍等'}),
            'source_detail': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '活动、渠道或推荐人'}),
            'industry': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '所属行业'}),
            'company_size': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '企业规模'}),
            'product_interest': forms.TextInput(attrs={'class': 'layui-input', 'placeholder': '意向产品或方案'}),
            'next_follow_at': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={'class': 'layui-input', 'type': 'datetime-local'},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['next_follow_at'].input_formats = ['%Y-%m-%dT%H:%M']

    def clean(self):
        cleaned_data = super().clean()
        identity_fields = ('company_name', 'contact_name', 'phone', 'email')
        for field_name in identity_fields:
            value = cleaned_data.get(field_name)
            if isinstance(value, str):
                cleaned_data[field_name] = value.strip()
        if not any(cleaned_data.get(field_name) for field_name in identity_fields):
            raise forms.ValidationError('企业、联系人、电话或邮箱至少填写一项')
        return cleaned_data


class QuoteForm(forms.ModelForm):
    class Meta:
        model = Quote
        fields = ['currency', 'valid_until', 'terms', 'notes']
        widgets = {
            'currency': forms.TextInput(attrs={'class': 'layui-input', 'maxlength': 3}),
            'valid_until': forms.DateInput(attrs={'class': 'layui-input', 'type': 'date'}),
            'terms': forms.Textarea(attrs={'class': 'layui-textarea', 'rows': 4}),
            'notes': forms.Textarea(attrs={'class': 'layui-textarea', 'rows': 3}),
        }

    def clean_currency(self):
        value = (self.cleaned_data.get('currency') or 'CNY').strip().upper()
        if len(value) != 3 or not value.isalpha():
            raise forms.ValidationError('币种必须是三位字母代码')
        return value
