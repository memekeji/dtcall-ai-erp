from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from apps.customer.crm.permissions import customer_scope, opportunity_scope
from apps.customer.models import Contact, CustomerOrder
from apps.department.models import Department
from apps.user.department_scope import filter_departments_by_scope, filter_employees_by_department

from .models import AttendanceCorrection, AttendanceRule, FieldVisit, MeetingRecord, Schedule, VisitorAppointment, VisitorRestriction
from .workforce import location_data


class LocalDateTime(forms.DateTimeInput):
    input_type = 'datetime-local'


class LocalDateTimeField(forms.DateTimeField):
    widget = LocalDateTime

    def to_python(self, value):
        value = super().to_python(value)
        if value and not settings.USE_TZ and timezone.is_aware(value):
            return timezone.make_naive(value)
        return value


class RuleForm(forms.ModelForm):
    flex_before = forms.IntegerField(label='允许提前上班（分钟）', min_value=0, max_value=120, initial=0, required=False)
    flex_after = forms.IntegerField(label='允许延后上班（分钟）', min_value=0, max_value=120, initial=0, required=False)

    class Meta:
        model = AttendanceRule
        fields = '__all__'
        widgets = {key: forms.TimeInput(attrs={'type': 'time'}) for key in ('starts', 'ends')}

    def clean(self):
        data = super().clean()
        for key in ('flex_before', 'flex_after'):
            if key in data and data[key] is None:
                data[key] = 0
        if data.get('starts') and data['starts'] == data.get('ends'):
            self.add_error('ends', '上下班时间不能相同')
        days = {part.strip() for part in data.get('weekdays', '').split(',')}
        if not days <= set('1234567'):
            self.add_error('weekdays', '请输入 1 至 7，以逗号分隔')
        else:
            data['weekdays'] = ','.join(sorted(days))
        if data.get('radius') or data.get('latitude') is not None or data.get('longitude') is not None:
            location_data(data.get('latitude'), data.get('longitude'), 0, required=True)
        return data


class ShiftForm(forms.Form):
    rule = forms.ModelChoiceField(AttendanceRule.objects.all(), label='班次')
    start = forms.DateField(label='开始日期', widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(label='结束日期', widget=forms.DateInput(attrs={'type': 'date'}))
    employee = forms.ModelChoiceField(get_user_model().objects.none(), label='员工（留空则按部门）', required=False)
    department = forms.ModelChoiceField(Department.objects.none(), label='部门（留空则按员工）', required=False)
    rest = forms.BooleanField(label='设为休息日', required=False)
    custom_start = forms.TimeField(label='临时上班时间', required=False, widget=forms.TimeInput(attrs={'type': 'time'}))
    custom_end = forms.TimeField(label='临时下班时间', required=False, widget=forms.TimeInput(attrs={'type': 'time'}))

    @property
    def base_fields_for_editor(self):
        return [self[name] for name in self.fields if not name.startswith('rotation_')]

    @property
    def rotation_fields(self):
        return [self[name] for name in self.fields if name.startswith('rotation_')]

    def __init__(self, actor, *args):
        super().__init__(*args)
        self.fields['department'].queryset = filter_departments_by_scope(Department.objects.filter(status=1), actor)
        self.fields['employee'].queryset = filter_employees_by_department(
            get_user_model().objects.filter(status=1, is_active=True), actor)
        choices = [('', '不占用轮班位置'), ('rest', '休息日')]
        choices.extend((str(rule.pk), rule.name) for rule in AttendanceRule.objects.order_by('name'))
        self.fields['rule'].label = '固定班次或轮班第 1 天'
        for index in range(2, 15):
            self.fields[f'rotation_{index}'] = forms.ChoiceField(label=f'轮班第 {index} 天', choices=choices, required=False)

    def clean(self):
        data = super().clean()
        start, end = data.get('start'), data.get('end')
        if start and end and not 0 <= (end - start).days <= 61:
            self.add_error('end', '每次排班最多 62 天，且结束日期不能早于开始日期')
        if bool(data.get('employee')) == bool(data.get('department')):
            raise forms.ValidationError('请选择一名员工或一个部门')
        rotation = [data.get(f'rotation_{index}', '') for index in range(2, 15)]
        if '' in rotation and any(rotation[rotation.index('') + 1:]):
            self.add_error(None, '轮班顺序必须连续，休息日请选择“休息日”')
        custom_start, custom_end = data.get('custom_start'), data.get('custom_end')
        if (custom_start is None) != (custom_end is None) or (custom_start is not None and custom_start == custom_end):
            self.add_error('custom_end', '临时时段须填写不同的上下班时间')
        if (custom_start is not None or any(rotation)) and data.get('rest'):
            self.add_error('rest', '整段休息不能与临时时段或轮班同时使用')
        if custom_start is not None and (start != end or any(rotation)):
            self.add_error('custom_start', '临时时段只适用于单日排班')
        data['rotation'] = [slot for slot in rotation if slot]
        return data


class CorrectionForm(forms.ModelForm):
    class Meta:
        model = AttendanceCorrection
        fields = ['kind', 'corrected_at', 'reason']
        labels = {'kind': '打卡类型', 'corrected_at': '补卡时间', 'reason': '申请原因'}
        field_classes = {'corrected_at': LocalDateTimeField}


class AppointmentForm(forms.ModelForm):
    needs_approval = forms.BooleanField(label='提交审批', required=False)

    def clean(self):
        data = super().clean()
        start, end = data.get('starts_at'), data.get('ends_at')
        if end and (end <= timezone.now() or (start and end <= start)):
            self.add_error('ends_at', '结束时间必须晚于开始时间和当前时间')
        return data


class VisitForm(AppointmentForm):
    class Meta:
        model = FieldVisit
        fields = ['customer', 'contact', 'opportunity', 'order', 'purpose', 'address', 'starts_at', 'ends_at']
        labels = dict(customer='客户', contact='联系人', opportunity='商机', order='销售订单', purpose='拜访目的',
                      address='计划地点', starts_at='开始时间', ends_at='结束时间')
        field_classes = dict.fromkeys(('starts_at', 'ends_at'), LocalDateTimeField)

    def __init__(self, actor, *args, customer_id=None, assign=False, **kwargs):
        super().__init__(*args, **kwargs)
        customers = customer_scope(actor)
        self.fields['customer'].queryset = customers.order_by('name', 'pk')
        if not str(customer_id).isascii() or not str(customer_id).isdigit() or len(str(customer_id)) > 18:
            customers = customers.none()
        else:
            customers = customers.filter(pk=customer_id)
        self.fields['contact'].queryset = Contact.objects.filter(customer__in=customers)
        self.fields['opportunity'].queryset = opportunity_scope(actor).filter(customer__in=customers)
        self.fields['order'].queryset = CustomerOrder.objects.filter(customer__in=customers, delete_time=0, order_type='sales') if (
            actor.has_perm('user.view_customer_order') or actor.has_perm('customer.view_customerorder')) else CustomerOrder.objects.none()
        if assign:
            employees = filter_employees_by_department(get_user_model().objects.filter(is_active=True, status=1), actor)
            self.fields['assignee'] = forms.ModelChoiceField(employees, label='拜访人员')

    def clean(self):
        data = super().clean()
        assignee, customer = data.get('assignee'), data.get('customer')
        if assignee and customer:
            if not assignee.has_perm('user.view_field_visits') or not customer_scope(assignee).filter(pk=customer.pk).exists():
                self.add_error('assignee', '拜访人员必须拥有外出拜访及此客户的访问权限')
            elif data.get('opportunity') and not opportunity_scope(assignee).filter(pk=data['opportunity'].pk).exists():
                self.add_error('opportunity', '拜访人员没有此商机的访问权限')
            elif data.get('order') and not (assignee.has_perm('user.view_customer_order') or assignee.has_perm('customer.view_customerorder')):
                self.add_error('order', '拜访人员没有查看订单的权限')
        return data


class VisitorForm(AppointmentForm):
    class Meta:
        model = VisitorAppointment
        fields = ['visitor_name', 'phone', 'document_last4', 'host', 'purpose', 'starts_at', 'ends_at', 'schedule', 'meeting']
        labels = dict(visitor_name='访客姓名', phone='联系方式', document_last4='证件后四位（选填）', host='被访人',
                      purpose='来访事由', starts_at='预计到访', ends_at='预计离场', schedule='关联日程', meeting='关联会议')
        field_classes = dict.fromkeys(('starts_at', 'ends_at'), LocalDateTimeField)

    def __init__(self, actor, *args):
        super().__init__(*args)
        users = get_user_model().objects.filter(status=1, is_active=True)
        if not actor.has_perm('user.operate_visitors'):
            users = filter_employees_by_department(users, actor) | users.filter(pk=actor.pk)
        self.fields['host'].queryset = users.order_by('name', 'pk')
        self.fields['host'].initial = actor.pk
        self.fields['schedule'].queryset = Schedule.objects.filter(admin_id=actor.pk, delete_time=0)
        self.fields['meeting'].queryset = MeetingRecord.objects.filter(is_deleted=False).filter(Q(host=actor) | Q(participants=actor)).distinct()

    def clean_phone(self):
        return normalize_phone(self.cleaned_data['phone'])

    def clean_document_last4(self):
        value = self.cleaned_data['document_last4'].upper()
        if value and (len(value) != 4 or not value.isascii() or not value.isalnum()):
            raise forms.ValidationError('请输入四位数字或字母')
        return value

    def clean(self):
        data = super().clean()
        host = data.get('host')
        schedule, meeting = data.get('schedule'), data.get('meeting')
        if host and schedule and schedule.admin_id != host.pk:
            self.add_error('schedule', '日程必须属于被访人')
        if host and meeting and meeting.host_id != host.pk and not meeting.participants.filter(pk=host.pk).exists():
            self.add_error('meeting', '被访人须为会议主持人或参会人')
        return data


def normalize_phone(value):
    if any(char not in '+0123456789 -()' for char in value):
        raise forms.ValidationError('请输入有效联系方式')
    value = ''.join(char for char in value if char.isdigit() or char == '+')
    if value and (not value.lstrip('+').isdigit() or value.count('+') > 1 or '+' in value[1:]):
        raise forms.ValidationError('请输入有效联系方式')
    return value


class RestrictionForm(forms.ModelForm):
    class Meta:
        model = VisitorRestriction
        fields = ['visitor_name', 'phone', 'reason']

    def clean_phone(self):
        value = normalize_phone(self.cleaned_data['phone'])
        if not value:
            raise forms.ValidationError('请输入联系方式')
        return value
