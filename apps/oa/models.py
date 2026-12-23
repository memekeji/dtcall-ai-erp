from uuid import uuid4

from django.db import models
from django.conf import settings
from django.utils import timezone
from apps.common.models import (
    SoftDeleteModel, BaseModel, StatusChoices,
    PriorityChoices, ApprovalStatusChoices
)
from apps.oa.constants import MeetingTypeChoices, MeetingStatusChoices


class MeetingRecordParticipant(models.Model):
    """会议记录参会人员关联表"""
    meetingrecord = models.ForeignKey(
        'MeetingRecord',
        on_delete=models.CASCADE,
        db_column='meetingrecord_id')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_column='user_id')

    class Meta:
        db_table = 'oa_meeting_record_participants'
        unique_together = ('meetingrecord', 'user')
        verbose_name = '会议记录与会人员'
        verbose_name_plural = '会议记录与会人员'


class MeetingRecordAttendee(models.Model):
    """会议记录实际出席人员关联表"""
    meetingrecord = models.ForeignKey(
        'MeetingRecord',
        on_delete=models.CASCADE,
        db_column='meetingrecord_id')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_column='user_id')

    class Meta:
        db_table = 'oa_meeting_record_attendees'
        unique_together = ('meetingrecord', 'user')
        verbose_name = '会议记录实际出席人员'
        verbose_name_plural = '会议记录实际出席人员'


class MeetingRecordSharedUser(models.Model):
    """会议记录共享人员关联表"""
    meetingrecord = models.ForeignKey(
        'MeetingRecord',
        on_delete=models.CASCADE,
        db_column='meetingrecord_id')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_column='user_id')

    class Meta:
        db_table = 'oa_meeting_record_shared_users'
        unique_together = ('meetingrecord', 'user')
        verbose_name = '会议记录共享人员'
        verbose_name_plural = '会议记录共享人员'


class MeetingRoom(SoftDeleteModel):
    """会议室管理"""
    name = models.CharField(max_length=100, verbose_name='会议室名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='会议室编号')
    location = models.CharField(max_length=200, verbose_name='会议室位置')
    capacity = models.IntegerField(default=10, verbose_name='容纳人数')

    has_projector = models.BooleanField(default=False, verbose_name='是否有投影仪')
    has_whiteboard = models.BooleanField(default=False, verbose_name='是否有白板')
    has_tv = models.BooleanField(default=False, verbose_name='是否有电视')
    has_phone = models.BooleanField(default=False, verbose_name='是否有电话')
    has_wifi = models.BooleanField(default=True, verbose_name='是否有WiFi')

    equipment_list = models.TextField(blank=True, verbose_name='设备清单')
    description = models.TextField(blank=True, verbose_name='会议室描述')

    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='管理员'
    )

    status = models.CharField(
        max_length=20,
        choices=StatusChoices.choices,
        default=StatusChoices.ACTIVE,
        verbose_name='状态'
    )

    class Meta:
        db_table = 'oa_meeting_room'
        verbose_name = '会议室'
        verbose_name_plural = verbose_name
        ordering = ['code']
        indexes = [
            models.Index(fields=['code'], name='idx_room_code'),
            models.Index(fields=['status'], name='idx_room_status'),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"

    def get_equipment_display(self):
        """获取设备显示信息"""
        equipment = []
        if self.has_projector:
            equipment.append('投影仪')
        if self.has_whiteboard:
            equipment.append('白板')
        if self.has_tv:
            equipment.append('电视')
        if self.has_phone:
            equipment.append('电话')
        if self.has_wifi:
            equipment.append('WiFi')
        return ', '.join(equipment) if equipment else '无'

    def is_available(self, start_time, end_time, exclude_meeting=None):
        """检查会议室是否可用"""

        conflicts = MeetingRecord.objects.filter(
            room=self,
            meeting_date__lt=end_time,
            meeting_end_time__gt=start_time,
            status__in=[
                MeetingStatusChoices.CONFIRMED,
                MeetingStatusChoices.IN_PROGRESS])

        if exclude_meeting:
            conflicts = conflicts.exclude(id=exclude_meeting.id)

        return not conflicts.exists()


class MeetingRecord(SoftDeleteModel):
    """会议记录模型"""
    title = models.CharField(max_length=255, verbose_name='会议主题')
    meeting_type = models.CharField(
        max_length=20,
        choices=MeetingTypeChoices.choices,
        default=MeetingTypeChoices.REGULAR,
        verbose_name='会议类型'
    )

    meeting_date = models.DateTimeField(verbose_name='会议开始时间')
    meeting_end_time = models.DateTimeField(verbose_name='会议结束时间')
    duration = models.IntegerField(default=60, verbose_name='会议时长(分钟)')

    room = models.ForeignKey(
        MeetingRoom,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='会议室'
    )
    location = models.CharField(
        max_length=200,
        blank=True,
        verbose_name='会议地点')

    host = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='hosted_meetings',
        verbose_name='主持人'
    )
    recorder = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='recorded_meetings',
        verbose_name='记录人'
    )
    department = models.ForeignKey(
        'user.Department',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='组织部门'
    )

    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='attended_meetings',
        verbose_name='参会人员',
        through='MeetingRecordParticipant'
    )
    attendees = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='signed_meetings',
        verbose_name='实际出席人员',
        through='MeetingRecordAttendee'
    )

    status = models.CharField(
        max_length=20,
        choices=MeetingStatusChoices.choices,
        default=MeetingStatusChoices.SCHEDULED,
        verbose_name='会议状态'
    )

    agenda = models.TextField(blank=True, verbose_name='会议议程')
    content = models.TextField(blank=True, verbose_name='会议内容')
    summary = models.TextField(blank=True, verbose_name='会议纪要摘要')
    resolution = models.TextField(blank=True, verbose_name='会议决议')
    action_items = models.TextField(blank=True, verbose_name='行动项')
    next_meeting = models.DateTimeField(
        null=True, blank=True, verbose_name='下次会议时间')

    # AI 智能分析扩展字段
    ai_generated_summary = models.TextField(blank=True, null=True, verbose_name='AI自动提取摘要')
    ai_extracted_tasks = models.JSONField(default=list, blank=True, verbose_name='AI提取待办任务')
    ai_transcript = models.TextField(blank=True, null=True, verbose_name='录音转文本内容')

    attachments = models.TextField(blank=True, verbose_name='会议附件')
    audio_file = models.FileField(
        upload_to='meeting_recordings/',
        blank=True,
        null=True,
        verbose_name='会议录音')
    shared_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='shared_meetings',
        verbose_name='共享人员',
        through='MeetingRecordSharedUser'
    )

    rating = models.IntegerField(
        choices=[(i, f'{i}分') for i in range(1, 6)],
        null=True,
        blank=True,
        verbose_name='会议评分'
    )
    feedback = models.TextField(blank=True, verbose_name='会议反馈')

    class Meta:
        db_table = 'oa_meeting_record'
        verbose_name = '会议记录'
        verbose_name_plural = verbose_name
        ordering = ['-meeting_date']
        indexes = [
            models.Index(fields=['meeting_date'], name='idx_meeting_date'),
            models.Index(fields=['host'], name='idx_meeting_host'),
            models.Index(fields=['department'], name='idx_meeting_dept'),
            models.Index(fields=['status'], name='idx_meeting_status'),
            models.Index(fields=['room'], name='idx_meeting_room'),
        ]

    def __str__(self):
        return f"{self.title} - {self.meeting_date.strftime('%Y-%m-%d %H:%M')}"

    def save(self, *args, **kwargs):
        if self.meeting_date and self.meeting_end_time:
            duration = self.meeting_end_time - self.meeting_date
            self.duration = int(duration.total_seconds() / 60)

        super().save(*args, **kwargs)

    @property
    def attendance_rate(self):
        """出席率"""
        total_participants = self.participants.count()
        actual_attendees = self.attendees.count()
        if total_participants > 0:
            return round((actual_attendees / total_participants) * 100, 2)
        return 0

    @property
    def is_past(self):
        """是否已过期"""
        return timezone.now() > self.meeting_end_time

    @property
    def host_id_safe(self):
        """安全获取主持人ID"""
        return self.host.id if self.host else None

    @property
    def host_name(self):
        """获取主持人名称"""
        return self.host.username if self.host else ''

    @property
    def recorder_name(self):
        """获取记录人名称"""
        return self.recorder.username if self.recorder else ''

    @property
    def room_name(self):
        """获取会议室名称"""
        return self.room.name if self.room else ''

    def get_status_color(self):
        """获取状态颜色"""
        status_colors = {
            MeetingStatusChoices.SCHEDULED: 'blue',
            MeetingStatusChoices.CONFIRMED: 'green',
            MeetingStatusChoices.IN_PROGRESS: 'orange',
            MeetingStatusChoices.COMPLETED: 'green',
            MeetingStatusChoices.CANCELLED: 'red',
            MeetingStatusChoices.POSTPONED: 'gray',
        }
        return status_colors.get(self.status, 'gray')

    def can_user_access(self, user):
        """检查用户是否有权限访问此会议记录"""
        if not user or not user.is_authenticated:
            return False
        uid = user.id
        return (
            self.recorder_id == uid or
            (self.host and self.host.id == uid) or
            self.participants.filter(id=uid).exists() or
            self.shared_users.filter(id=uid).exists()
        )


class OAMessage(SoftDeleteModel):
    """OA消息模型"""
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='创建时间',
        db_index=True)
    title = models.CharField(max_length=255, verbose_name='消息标题')
    content = models.TextField(verbose_name='消息内容')

    message_type = models.CharField(
        max_length=20,
        choices=[
            ('system', '系统消息'),
            ('notice', '通知消息'),
            ('personal', '个人消息'),
            ('group', '群组消息'),
        ],
        default='system',
        verbose_name='消息类型'
    )

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='oa_sent_messages',
        verbose_name='发送人'
    )

    receiver_type = models.CharField(
        max_length=20,
        choices=[
            ('user', '指定用户'),
            ('department', '指定部门'),
            ('role', '指定角色'),
            ('all', '全体用户'),
        ],
        default='user',
        verbose_name='接收类型'
    )
    receivers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='oa_received_messages',
        verbose_name='接收用户'
    )
    receiver_departments = models.ManyToManyField(
        'user.Department',
        blank=True,
        related_name='oa_received_messages',
        verbose_name='接收部门'
    )

    priority = models.IntegerField(
        choices=PriorityChoices.choices,
        default=PriorityChoices.MEDIUM,
        verbose_name='优先级'
    )
    is_draft = models.BooleanField(default=False, verbose_name='是否草稿')
    send_time = models.DateTimeField(
        null=True, blank=True, verbose_name='发送时间')

    attachments = models.TextField(blank=True, verbose_name='附件列表')

    parent_message = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='replies',
        verbose_name='父消息'
    )

    class Meta:
        db_table = 'oa_message'
        verbose_name = '消息管理'
        verbose_name_plural = verbose_name
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['sender'], name='idx_msg_sender'),
            models.Index(fields=['message_type'], name='idx_msg_type'),
            models.Index(fields=['send_time'], name='idx_msg_send_time'),
            models.Index(fields=['is_draft'], name='idx_msg_draft'),
            models.Index(fields=['priority'], name='idx_msg_priority'),
        ]

    def __str__(self):
        return self.title

    def get_priority_color(self):
        """获取优先级颜色"""
        priority_colors = {
            PriorityChoices.LOW: 'gray',
            PriorityChoices.MEDIUM: 'blue',
            PriorityChoices.HIGH: 'orange',
            PriorityChoices.URGENT: 'red',
        }
        return priority_colors.get(self.priority, 'gray')


class OAMessageReadRecord(BaseModel):
    """消息阅读记录"""
    message = models.ForeignKey(
        OAMessage,
        on_delete=models.CASCADE,
        related_name='read_records',
        verbose_name='消息'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        verbose_name='阅读用户'
    )
    is_read = models.BooleanField(default=False, verbose_name='是否已读')
    read_time = models.DateTimeField(
        null=True, blank=True, verbose_name='阅读时间')

    class Meta:
        db_table = 'oa_message_read_record'
        verbose_name = '消息阅读记录'
        verbose_name_plural = verbose_name
        unique_together = ['message', 'user']
        indexes = [
            models.Index(fields=['message'], name='idx_msg_read_message'),
            models.Index(fields=['user'], name='idx_msg_read_user'),
            models.Index(fields=['is_read'], name='idx_msg_read_status'),
        ]

    def __str__(self):
        return f"{self.user.name} - {self.message.title}"


class ApprovalFlow(SoftDeleteModel):
    """审批流程"""
    name = models.CharField(max_length=100, verbose_name='流程名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='流程代码')
    description = models.TextField(blank=True, verbose_name='流程描述')

    flow_type = models.CharField(
        max_length=20,
        choices=[
            ('expense', '报销审批'),
            ('leave', '请假审批'),
            ('purchase', '采购审批'),
            ('contract', '合同审批'),
            ('other', '其他审批'),
        ],
        default='other',
        verbose_name='流程类型'
    )

    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    is_default = models.BooleanField(default=False, verbose_name='是否默认流程')

    departments = models.ManyToManyField(
        'user.Department',
        blank=True,
        verbose_name='适用部门'
    )

    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        verbose_name='创建人'
    )

    class Meta:
        db_table = 'oa_approval_flow'
        verbose_name = '审批流程'
        verbose_name_plural = verbose_name
        ordering = ['code']
        indexes = [
            models.Index(fields=['code'], name='idx_flow_code'),
            models.Index(fields=['flow_type'], name='idx_flow_type'),
            models.Index(fields=['is_active'], name='idx_flow_active'),
        ]

    def __str__(self):
        return self.name


class ApprovalStep(BaseModel):
    """审批步骤"""
    flow = models.ForeignKey(
        ApprovalFlow,
        on_delete=models.CASCADE,
        related_name='steps',
        verbose_name='审批流程'
    )
    name = models.CharField(max_length=100, verbose_name='步骤名称')
    step_order = models.IntegerField(verbose_name='步骤顺序')

    approver_type = models.CharField(
        max_length=20,
        choices=[
            ('user', '指定用户'),
            ('role', '指定角色'),
            ('department_leader', '部门负责人'),
            ('direct_supervisor', '直属上级'),
        ],
        default='user',
        verbose_name='审批人类型'
    )
    approvers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        verbose_name='审批人'
    )

    is_required = models.BooleanField(default=True, verbose_name='是否必须')
    can_skip = models.BooleanField(default=False, verbose_name='是否可跳过')
    timeout_hours = models.IntegerField(default=24, verbose_name='超时时间(小时)')

    class Meta:
        db_table = 'oa_approval_step'
        verbose_name = '审批步骤'
        verbose_name_plural = verbose_name
        ordering = ['flow', 'step_order']
        indexes = [
            models.Index(fields=['flow'], name='idx_step_flow'),
            models.Index(fields=['step_order'], name='idx_step_order'),
        ]

    def __str__(self):
        return f"{self.flow.name} - {self.name}"


class ApprovalRequest(SoftDeleteModel):
    """审批申请"""
    title = models.CharField(max_length=255, verbose_name='申请标题')
    content = models.TextField(verbose_name='申请内容')

    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='approval_requests',
        verbose_name='申请人'
    )
    department = models.ForeignKey(
        'user.Department',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='申请部门'
    )

    flow = models.ForeignKey(
        ApprovalFlow,
        on_delete=models.CASCADE,
        verbose_name='审批流程'
    )
    current_step = models.ForeignKey(
        ApprovalStep,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='当前步骤'
    )

    status = models.CharField(
        max_length=20,
        choices=ApprovalStatusChoices.choices,
        default=ApprovalStatusChoices.PENDING,
        verbose_name='审批状态'
    )

    submit_time = models.DateTimeField(auto_now_add=True, verbose_name='提交时间')
    complete_time = models.DateTimeField(
        null=True, blank=True, verbose_name='完成时间')

    attachments = models.TextField(blank=True, verbose_name='附件列表')
    unified_approval = models.OneToOneField(
        'approval.Approval',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='oa_request',
        verbose_name='统一审批关联',
    )

    class Meta:
        db_table = 'oa_approval_request'
        verbose_name = '审批申请'
        verbose_name_plural = verbose_name
        ordering = ['-submit_time']
        indexes = [
            models.Index(fields=['applicant'], name='idx_approval_applicant'),
            models.Index(fields=['flow'], name='idx_approval_flow'),
            models.Index(fields=['status'], name='idx_approval_status'),
            models.Index(fields=['submit_time'], name='idx_approval_submit'),
        ]

    def __str__(self):
        return self.title

    def get_status_color(self):
        """获取状态颜色"""
        status_colors = {
            ApprovalStatusChoices.DRAFT: 'gray',
            ApprovalStatusChoices.PENDING: 'orange',
            ApprovalStatusChoices.IN_REVIEW: 'blue',
            ApprovalStatusChoices.APPROVED: 'green',
            ApprovalStatusChoices.REJECTED: 'red',
            ApprovalStatusChoices.CANCELLED: 'gray',
        }
        return status_colors.get(self.status, 'gray')


class ApprovalRecord(BaseModel):
    """审批记录"""
    request = models.ForeignKey(
        ApprovalRequest,
        on_delete=models.CASCADE,
        related_name='approval_records',
        verbose_name='审批申请'
    )
    step = models.ForeignKey(
        ApprovalStep,
        on_delete=models.CASCADE,
        verbose_name='审批步骤'
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        verbose_name='审批人'
    )

    result = models.CharField(
        max_length=20,
        choices=[
            ('approved', '同意'),
            ('rejected', '拒绝'),
            ('returned', '退回'),
        ],
        verbose_name='审批结果'
    )
    comment = models.TextField(blank=True, verbose_name='审批意见')
    approval_time = models.DateTimeField(
        auto_now_add=True, verbose_name='审批时间')

    class Meta:
        db_table = 'oa_approval_record'
        verbose_name = '审批记录'
        verbose_name_plural = verbose_name
        ordering = ['-approval_time']
        indexes = [
            models.Index(fields=['request'], name='idx_approval_rec_request'),
            models.Index(
                fields=['approver'],
                name='idx_approval_rec_approver'),
            models.Index(fields=['result'], name='idx_approval_rec_result'),
        ]

    def __str__(self):
        return f"{self.request.title} - {self.approver.name}"


class Approval(models.Model):
    """原审批记录（兼容旧表）"""
    class Meta:
        app_label = 'oa'
        db_table = 'mimu_flow_record'
        verbose_name = '审批记录'
        verbose_name_plural = verbose_name
    action_id = models.IntegerField(default=0, verbose_name="审批内容ID")
    check_type = models.SmallIntegerField(
        default=1, verbose_name='审批类型', choices=[
            (1, '自由审批'), (2, '固定审批')])
    check_table = models.CharField(
        max_length=255,
        default='审批数据表',
        verbose_name="审批数据表")
    flow_id = models.IntegerField(verbose_name="审批流程ID", default=0)
    step_id = models.IntegerField(default=0, verbose_name="审批步骤ID")
    check_uid = models.IntegerField(default=0, verbose_name="审批人ID")
    check_time = models.BigIntegerField(verbose_name="审批时间", default=0)
    check_status = models.SmallIntegerField(
        default=0,
        verbose_name="审批状态",
        choices=[(0, '发起'), (1, '通过'), (2, '拒绝'), (3, '撤销')]
    )
    content = models.CharField(max_length=500, default='', verbose_name="审批意见")
    delete_time = models.BigIntegerField(default=0, verbose_name="删除时间")

    def __str__(self):
        return self.content


class Schedule(models.Model):
    """工作日程"""
    work_id = models.PositiveIntegerField(default=0, verbose_name='汇报工作ID')
    title = models.CharField(max_length=255, verbose_name="标题", default='')
    start_time = models.DateTimeField(verbose_name="开始时间")
    end_time = models.DateTimeField(verbose_name="结束时间")
    labor_time = models.FloatField(default=0.0, verbose_name="工时")
    admin_id = models.IntegerField(default=1, verbose_name="用户ID")
    did = models.IntegerField(default=1, verbose_name="部门ID")
    labor_type = models.IntegerField(default=1, verbose_name="工作类型")
    cid = models.IntegerField(null=True, blank=True, verbose_name="工作分类ID")
    tid = models.IntegerField(null=True, blank=True, verbose_name="任务ID")
    content = models.TextField(blank=True, verbose_name="内容")
    delete_time = models.BigIntegerField(default=0, verbose_name="删除时间")
    create_time = models.BigIntegerField(default=0, verbose_name="创建时间")
    update_time = models.BigIntegerField(default=0, verbose_name="更新时间")

    class Meta:
        db_table = 'oa_schedule'
        verbose_name = '工作日程'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.title


class AttendanceRule(models.Model):
    name = models.CharField('班次名称', max_length=80, unique=True)
    starts = models.TimeField('上班时间')
    ends = models.TimeField('下班时间')
    weekdays = models.CharField('工作日（1 至 7，逗号分隔）', max_length=13, default='1,2,3,4,5')
    late_minutes = models.PositiveSmallIntegerField('迟到宽限分钟', default=0)
    early_minutes = models.PositiveSmallIntegerField('早退宽限分钟', default=0)
    flex_before = models.PositiveSmallIntegerField('允许提前上班（分钟）', default=0)
    flex_after = models.PositiveSmallIntegerField('允许延后上班（分钟）', default=0)
    location_name = models.CharField('办公地点', max_length=120, blank=True)
    latitude = models.DecimalField('纬度', max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField('经度', max_digits=9, decimal_places=6, null=True, blank=True)
    radius = models.PositiveIntegerField('围栏半径（米，0 表示关闭）', default=0)

    def __str__(self):
        return self.name


class AttendanceDay(models.Model):
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    department_id = models.PositiveIntegerField(db_index=True, default=0)
    work_date = models.DateField(db_index=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    rest = models.BooleanField(default=False)
    rule_snapshot = models.JSONField(default=dict, blank=True)
    result = models.JSONField(default=dict, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True,
                                  related_name='+')

    class Meta:
        ordering = ['-work_date', 'employee_id']
        constraints = [
            models.UniqueConstraint(fields=['employee', 'work_date'], name='oa_workday_employee_date'),
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')), name='oa_workday_time_order'),
        ]


class AttendancePunch(models.Model):
    KIND = [('in', '上班打卡'), ('out', '下班打卡')]
    day = models.ForeignKey(AttendanceDay, on_delete=models.PROTECT, related_name='punches')
    kind = models.CharField(max_length=3, choices=KIND)
    recorded_at = models.DateTimeField()
    device_at = models.DateTimeField(null=True, blank=True)
    device = models.CharField(max_length=32, default='web')
    location = models.JSONField(default=dict, blank=True)
    anomaly = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['day', 'kind'], name='oa_punch_day_kind')]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            from django.core.exceptions import ValidationError
            raise ValidationError('原始打卡不可修改，请使用补卡审批')
        return super().save(*args, **kwargs)


class AttendanceCorrection(models.Model):
    day = models.ForeignKey(AttendanceDay, on_delete=models.PROTECT, related_name='corrections')
    kind = models.CharField(max_length=3, choices=AttendancePunch.KIND)
    corrected_at = models.DateTimeField()
    reason = models.CharField(max_length=300)
    approval = models.OneToOneField('approval.Approval', null=True, on_delete=models.PROTECT,
                                   related_name='attendance_correction')

    def __str__(self):
        return f'{self.day.work_date} {self.get_kind_display()}：{self.reason[:50]}'


class FieldVisit(models.Model):
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    department_id = models.PositiveIntegerField(db_index=True, default=0)
    customer = models.ForeignKey('customer.Customer', on_delete=models.PROTECT)
    contact = models.ForeignKey('customer.Contact', on_delete=models.SET_NULL, null=True, blank=True)
    opportunity = models.ForeignKey('crm.Opportunity', on_delete=models.SET_NULL, null=True, blank=True)
    order = models.ForeignKey('customer.CustomerOrder', on_delete=models.SET_NULL, null=True, blank=True)
    customer_name = models.CharField(max_length=255, blank=True)
    purpose = models.CharField(max_length=200)
    address = models.CharField(max_length=300)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    approval = models.OneToOneField('approval.Approval', null=True, blank=True, on_delete=models.PROTECT,
                                   related_name='field_visit')
    activity = models.OneToOneField('crm.SalesActivity', null=True, blank=True, on_delete=models.PROTECT)
    result = models.TextField(blank=True)
    next_step = models.CharField(max_length=300, blank=True)
    attachments = models.ManyToManyField('disk.DiskFile', blank=True, related_name='field_visits')
    finished_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name='+')
    review_note = models.CharField(max_length=300, blank=True)
    accepted = models.BooleanField(default=False)

    class Meta:
        ordering = ['-starts_at', '-pk']
        indexes = [models.Index(fields=['employee', 'starts_at'], name='oa_fieldvisit_emp_start')]
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')),
                                              name='oa_fieldvisit_time_order')]

    def __str__(self):
        return self.purpose

    @property
    def status_label(self):
        if self.cancelled_at:
            return '已取消'
        if self.reviewed_at:
            return '已审核计入外勤' if self.accepted else '已审核不计入'
        if self.finished_at:
            return '已完成，待审核'
        if self.activity_id:
            return '已签到'
        if self.approval_id and self.approval.status != 2:
            return self.approval.get_status_display()
        return '待签到'


class VisitorAppointment(models.Model):
    class Status(models.TextChoices):
        BOOKED = 'booked', '待确认'
        CONFIRMED = 'confirmed', '已确认'
        ARRIVED = 'arrived', '在访'
        DEPARTED = 'departed', '已离场'
        CANCELLED = 'cancelled', '已取消'

    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    department_id = models.PositiveIntegerField(db_index=True, default=0)
    visitor_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=32, blank=True)
    document_last4 = models.CharField(max_length=4, blank=True)
    purpose = models.CharField(max_length=200)
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField()
    schedule = models.ForeignKey(Schedule, null=True, blank=True, on_delete=models.SET_NULL)
    meeting = models.ForeignKey(MeetingRecord, null=True, blank=True, on_delete=models.SET_NULL)
    approval = models.OneToOneField('approval.Approval', null=True, blank=True, on_delete=models.PROTECT,
                                   related_name='visitor_appointment')
    reference = models.UUIDField(default=uuid4, unique=True, editable=False)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.BOOKED)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    arrived_at = models.DateTimeField(null=True, blank=True)
    departed_at = models.DateTimeField(null=True, blank=True)
    arrived_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name='+')
    departed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name='+')
    reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-starts_at', '-pk']
        indexes = [models.Index(fields=['status', 'ends_at'], name='oa_visitor_status_end')]
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')),
                                              name='oa_visitor_time_order')]

    def __str__(self):
        return self.purpose

    @property
    def masked_phone(self):
        return f'••••{self.phone[-4:]}' if self.phone else ''

    @property
    def overdue(self):
        return self.status == self.Status.ARRIVED and self.ends_at < timezone.now()


class VisitorRestriction(models.Model):
    visitor_name = models.CharField('访客姓名', max_length=100)
    phone = models.CharField('联系方式', max_length=32)
    reason = models.CharField('限制原因', max_length=200)
    active = models.BooleanField('启用', default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['visitor_name', 'phone'], name='oa_visitor_restriction_key')]
