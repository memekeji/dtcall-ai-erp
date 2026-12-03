from datetime import datetime, timedelta
from math import asin, cos, isfinite, radians, sin, sqrt

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.approval.services.business_approval import submit_business_record
from apps.customer.crm.mobile_activity import check_in_visit
from apps.customer.crm.permissions import customer_scope
from apps.user.department_scope import visible_department_ids

from .models import AttendanceCorrection, AttendanceDay, AttendancePunch, FieldVisit, VisitorAppointment, VisitorRestriction


def local_time(value):
    return timezone.localtime(value) if timezone.is_aware(value) else value


def department_scope(queryset, user):
    departments = visible_department_ids(user)
    return queryset if departments is None else queryset.filter(department_id__in=departments)


def require(user, permission):
    if not user.has_perm(f'user.{permission}'):
        raise PermissionDenied


def location_data(latitude, longitude, accuracy, required=False):
    if all(value in ('', None) for value in (latitude, longitude, accuracy)) and not required:
        return {}
    try:
        lat, lon, meters = map(float, (latitude, longitude, accuracy))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError('请提供有效的定位信息') from exc
    if not all(map(isfinite, (lat, lon, meters))) or not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= meters <= 9999999.99):
        raise ValidationError('定位信息超出有效范围')
    return {'latitude': round(lat, 6), 'longitude': round(lon, 6), 'accuracy': round(meters, 2)}


def geofence_error(rule, location):
    if not rule.get('radius'):
        return ''
    if not location:
        return '未取得办公地点定位'
    lat1, lon1, lat2, lon2 = map(radians, (rule['latitude'], rule['longitude'],
                                            location['latitude'], location['longitude']))
    half_chord = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    distance = 12742000 * asin(sqrt(min(1, half_chord)))
    if distance > rule['radius']:
        return '超出办公地点范围'
    if location['accuracy'] > rule['radius']:
        return '定位精度不足'
    return ''


def shift_flex(day):
    return (timedelta(minutes=day.rule_snapshot.get('flex_before', 0)),
            timedelta(minutes=day.rule_snapshot.get('flex_after', 0)))


def effective_shift(day, clock_in=None):
    early, late = shift_flex(day)
    offset = min(late, max(-early, clock_in - day.starts_at)) if clock_in else timedelta()
    return day.starts_at + offset, day.ends_at + offset


def punch_window(day, timestamp):
    early, late = shift_flex(day)
    extra = timedelta(hours=2)
    return day.starts_at - early - extra <= timestamp <= day.ends_at + late + extra


def attendance_days_at(employee, timestamp):
    margin = timedelta(hours=2)
    days = AttendanceDay.objects.select_for_update().filter(
        employee=employee, starts_at__lte=timestamp + margin, ends_at__gt=timestamp - margin, rest=False)
    return [day for day in days if day.starts_at - shift_flex(day)[0] <= timestamp < day.ends_at + shift_flex(day)[1]]


def assign_shift(employee, work_date, rule, rest=False, *, respect_weekdays=True, custom_start=None, custom_end=None):
    zone = timezone.get_current_timezone()
    starts, ends = custom_start or rule.starts, custom_end or rule.ends
    start = datetime.combine(work_date, starts)
    end = datetime.combine(work_date + timedelta(days=ends < starts), ends)
    if settings.USE_TZ:
        start, end = timezone.make_aware(start, zone), timezone.make_aware(end, zone)
    snapshot = {
        'name': rule.name, 'late_minutes': rule.late_minutes, 'early_minutes': rule.early_minutes,
        'flex_before': rule.flex_before, 'flex_after': rule.flex_after,
        'location_name': rule.location_name, 'radius': rule.radius,
        'latitude': float(rule.latitude) if rule.latitude is not None else None,
        'longitude': float(rule.longitude) if rule.longitude is not None else None,
    }
    with transaction.atomic():
        # Serialize concurrent schedules for the same employee, including adjacent cross-day shifts.
        type(employee).objects.select_for_update().get(pk=employee.pk)
        days = AttendanceDay.objects.filter(employee=employee)
        day = days.select_for_update().filter(work_date=work_date).first()
        if day and (day.locked_at or day.punches.exists() or day.corrections.exists()):
            raise ValidationError(f'{employee} {work_date}已有考勤记录，不能调班')
        is_rest = rest or (respect_weekdays and str(work_date.isoweekday()) not in rule.weekdays.split(','))
        if not is_rest:
            first = start - timedelta(minutes=rule.flex_before)
            last = end + timedelta(minutes=rule.flex_after)
            nearby = days.exclude(work_date=work_date).filter(rest=False, work_date__range=(
                work_date - timedelta(days=2), work_date + timedelta(days=2)))
            for other in nearby:
                early, late = shift_flex(other)
                if other.starts_at - early < last and other.ends_at + late > first:
                    raise ValidationError(f'{employee} {work_date}与已有班次重叠（含弹性时段）')
        return days.update_or_create(work_date=work_date, defaults={
            'employee': employee, 'department_id': employee.did or 0, 'starts_at': start,
            'ends_at': end, 'rest': is_rest, 'rule_snapshot': snapshot,
        })[0]


@transaction.atomic
def punch(day_id, employee, kind, latitude=None, longitude=None, accuracy=None, device_at=None):
    day = AttendanceDay.objects.select_for_update().get(pk=day_id, employee=employee)
    now = timezone.now()
    if kind not in dict(AttendancePunch.KIND) or day.rest or day.locked_at:
        raise ValidationError('当前班次不能打卡')
    existing = day.punches.filter(kind=kind).first()
    if existing:
        return existing
    if not punch_window(day, now):
        raise ValidationError('超出班次打卡窗口，请申请补卡')
    if kind == 'in' and day.punches.filter(kind='out').exists():
        raise ValidationError('已下班打卡，请通过补卡更正上班时间')
    location = location_data(latitude, longitude, accuracy)
    if device_at and timezone.is_aware(device_at) and not settings.USE_TZ:
        device_at = timezone.make_naive(device_at)
    return AttendancePunch.objects.create(day=day, kind=kind, recorded_at=now, device_at=device_at,
                                          location=location, anomaly=geofence_error(day.rule_snapshot, location))


@transaction.atomic
def submit_workforce_approval(record, kind, actor):
    if kind == 'attendance_correction':
        content = f'{record.get_kind_display()} {local_time(record.corrected_at):%Y-%m-%d %H:%M}\n{record.reason}'
    else:
        content = f'{record.purpose}\n{local_time(record.starts_at):%Y-%m-%d %H:%M} 至 {local_time(record.ends_at):%Y-%m-%d %H:%M}'
        if kind == 'field_visit':
            content += f'\n客户：{record.customer_name}\n地点：{record.address}'
    approval = submit_business_record(record, kind, actor, content=content)
    if approval.status != 1 or not approval.tasks.filter(status='pending', handler__isnull=False).exclude(handler=actor).exists():
        raise ValidationError('未找到有效的审批人，请检查部门负责人和审批流程配置')
    if approval.tasks.filter(status='pending', handler=actor).exists():
        raise ValidationError('申请人不能审批本人申请，请调整审批流程')
    return approval


@transaction.atomic
def request_correction(day_id, employee, kind, corrected_at, reason):
    day = AttendanceDay.objects.select_for_update().get(pk=day_id, employee=employee)
    if day.locked_at or day.rest or kind not in dict(AttendancePunch.KIND):
        raise ValidationError('该班次不能补卡')
    if not punch_window(day, corrected_at) or corrected_at > timezone.now():
        raise ValidationError('补卡时间必须位于该班次打卡窗口且不能晚于当前时间')
    if day.corrections.filter(kind=kind, approval__status=1).exists():
        raise ValidationError('同类补卡申请正在审批')
    record = AttendanceCorrection.objects.create(day=day, kind=kind, corrected_at=corrected_at, reason=reason)
    submit_workforce_approval(record, 'attendance_correction', employee)
    return record


@transaction.atomic
def settle_day(day_id, reviewer, note=''):
    require(reviewer, 'manage_attendance')
    from apps.payroll.services import time_approvals

    day = department_scope(AttendanceDay.objects.select_for_update(), reviewer).get(pk=day_id)
    if day.locked_at:
        return day
    if day.employee_id == reviewer.pk and not reviewer.is_superuser:
        raise PermissionDenied('不能锁定本人的考勤日结')
    if day.corrections.filter(approval__status=1).exists():
        raise ValidationError('请先处理未完成的补卡审批')
    early, late = shift_flex(day)
    shift_visits = FieldVisit.objects.filter(employee=day.employee, activity__occurred_at__gte=day.starts_at - early,
                                            activity__occurred_at__lt=day.ends_at + late)
    if not day.rest and shift_visits.filter(reviewed_at__isnull=True).exists():
        raise ValidationError('请先审核此班次内已签到的外出拜访')
    punches = {item.kind: item for item in day.punches.all()}
    corrections = {item.kind: item for item in day.corrections.filter(approval__status=2).order_by('pk')}
    anomalies = [item.anomaly for kind, item in punches.items() if kind not in corrections and item.anomaly]
    if anomalies and not note.strip():
        raise ValidationError('请填写定位异常的审核说明')
    times = {kind: item.recorded_at for kind, item in punches.items()}
    times.update({kind: item.corrected_at for kind, item in corrections.items()})
    started, ended = times.get('in'), times.get('out')
    expected_start, expected_end = effective_shift(day, started)
    if started is None and not day.rest:
        expected_end += shift_flex(day)[1]
    if timezone.now() < expected_end:
        raise ValidationError('实际排班时段结束后才能结算')
    if started and ended and started > ended:
        raise ValidationError('上班打卡晚于下班打卡，请先补卡更正')
    visits = shift_visits.filter(accepted=True, reviewed_at__isnull=False) if not day.rest else shift_visits.none()
    approvals = time_approvals(day.employee, day.work_date, day.work_date)
    leave = sum(amount for _, kind, amount in approvals if kind == 'leave')
    overtime = sum(amount for _, kind, amount in approvals if kind == 'overtime')
    day.result = {
        'late': bool(started and started > expected_start + timedelta(minutes=day.rule_snapshot.get('late_minutes', 0))),
        'early': bool(ended and ended < expected_end - timedelta(minutes=day.rule_snapshot.get('early_minutes', 0))),
        'absent': not day.rest and not started and not ended and leave < 1 and not visits,
        'incomplete': not day.rest and bool(started) != bool(ended),
        'worked': bool(started and ended), 'rest': day.rest,
        'leave_days': str(leave), 'overtime_hours': str(overtime), 'visit_ids': [item.pk for item in visits],
        'approval_ids': sorted({approval.pk for approval, _, _ in approvals} | {item.approval_id for item in corrections.values()}),
        'punch_ids': [item.pk for item in punches.values()], 'anomalies': anomalies, 'review_note': note.strip(),
        'clock_in': started.isoformat() if started else None, 'clock_out': ended.isoformat() if ended else None,
        'expected_start': expected_start.isoformat(), 'expected_end': expected_end.isoformat(),
    }
    day.locked_by = reviewer
    day.locked_at = timezone.now()
    day.save(update_fields=['result', 'locked_by', 'locked_at'])
    return day


@transaction.atomic
def visit_checkin(visit_id, actor, latitude, longitude, accuracy):
    visit = FieldVisit.objects.select_for_update().get(pk=visit_id, employee=actor)
    if not customer_scope(actor).filter(pk=visit.customer_id).exists():
        raise PermissionDenied('当前没有该客户的访问权限')
    if visit.cancelled_at or visit.reviewed_at or (visit.approval_id and visit.approval.status != 2):
        raise ValidationError('拜访已取消或审批尚未通过')
    if visit.activity_id:
        return visit.activity
    now = timezone.now()
    if not visit.starts_at - timedelta(hours=1) <= now <= visit.ends_at + timedelta(hours=2):
        raise ValidationError('已超出签到窗口，请重新安排拜访')
    matching_days = attendance_days_at(actor, now)
    if any(day.locked_at for day in matching_days):
        raise ValidationError('对应考勤已经锁定')
    location = location_data(latitude, longitude, accuracy, required=True)
    activity, _ = check_in_visit(customer=visit.customer, actor=actor, latitude=location['latitude'],
                                 longitude=location['longitude'], accuracy_meters=location['accuracy'],
                                 address=visit.address, device_recorded_at=now, notes=visit.purpose)
    activity.contact_id = visit.contact_id
    activity.opportunity_id = visit.opportunity_id
    activity.save(update_fields=['contact', 'opportunity', 'updated_at'])
    visit.activity = activity
    visit.save(update_fields=['activity'])
    return activity


@transaction.atomic
def finish_visit(visit_id, actor, result, next_step, attachments=()):
    visit = FieldVisit.objects.select_for_update().get(pk=visit_id, employee=actor)
    if not customer_scope(actor).filter(pk=visit.customer_id).exists():
        raise PermissionDenied
    if not visit.activity_id or visit.cancelled_at or visit.reviewed_at:
        raise ValidationError('当前状态不能提交拜访结果')
    if not visit.finished_at:
        visit.result = result
        visit.next_step = next_step
        visit.finished_at = timezone.now()
        visit.save(update_fields=['result', 'next_step', 'finished_at'])
        visit.attachments.set(attachments)
        activity = visit.activity
        activity.content = '\n'.join(filter(None, (visit.purpose, result, next_step)))
        activity.save(update_fields=['content', 'updated_at'])
    return visit


@transaction.atomic
def review_visit(visit_id, reviewer, accepted, note):
    require(reviewer, 'manage_field_visits')
    visit = department_scope(FieldVisit.objects.select_for_update(), reviewer).get(pk=visit_id)
    if visit.employee_id == reviewer.pk:
        raise PermissionDenied('不能审核本人拜访')
    if visit.cancelled_at or visit.reviewed_at or (accepted and not visit.finished_at):
        raise ValidationError('只有完成的拜访可以计入考勤，未完成的记录可审核为不计入')
    if accepted:
        days = attendance_days_at(visit.employee, visit.activity.occurred_at)
        if any(day.locked_at for day in days):
            raise ValidationError('对应考勤已锁定')
    visit.reviewed_by = reviewer
    visit.reviewed_at = timezone.now()
    visit.review_note = note
    visit.accepted = accepted
    visit.save(update_fields=['reviewed_by', 'reviewed_at', 'review_note', 'accepted'])
    return visit


def visitor_is_restricted(record):
    return bool(record.phone and VisitorRestriction.objects.filter(visitor_name=record.visitor_name,
                                                                  phone=record.phone, active=True).exists())


@transaction.atomic
def transition_visitor(appointment_id, actor, target):
    appointment = VisitorAppointment.objects.select_for_update().get(pk=appointment_id)
    status = VisitorAppointment.Status
    if target == status.CONFIRMED and appointment.host_id != actor.pk:
        raise PermissionDenied('仅被访人可以确认预约')
    if target in (status.ARRIVED, status.DEPARTED):
        require(actor, 'operate_visitors')
    if target == status.CANCELLED and actor.pk not in (appointment.host_id, appointment.created_by_id):
        raise PermissionDenied
    if appointment.status == target:
        return appointment
    valid = {status.CONFIRMED: (status.BOOKED,), status.ARRIVED: (status.CONFIRMED,),
             status.DEPARTED: (status.ARRIVED,), status.CANCELLED: (status.BOOKED, status.CONFIRMED)}
    if appointment.status not in valid.get(target, ()):
        raise ValidationError('当前预约状态不能执行此操作')
    now = timezone.now()
    fields = ['status']
    if target in (status.CONFIRMED, status.ARRIVED):
        if now >= appointment.ends_at:
            raise ValidationError('该预约已过期，请重新预约')
        if visitor_is_restricted(appointment):
            raise ValidationError('该访客受访问限制')
        if appointment.approval_id and appointment.approval.status != 2:
            raise ValidationError('特殊访问审批尚未通过')
    if target == status.ARRIVED and now < appointment.starts_at - timedelta(hours=1):
        raise ValidationError('最多提前一小时登记到访')
    timestamp = {status.CONFIRMED: 'confirmed_at', status.ARRIVED: 'arrived_at', status.DEPARTED: 'departed_at'}.get(target)
    if timestamp:
        setattr(appointment, timestamp, now)
        fields.append(timestamp)
    if target in (status.ARRIVED, status.DEPARTED):
        field = 'arrived_by' if target == status.ARRIVED else 'departed_by'
        setattr(appointment, field, actor)
        fields.append(field)
    appointment.status = target
    appointment.save(update_fields=fields)
    return appointment


@transaction.atomic
def notify_overdue_visitor(appointment_id):
    from apps.message.services import MessageService

    appointment = VisitorAppointment.objects.select_for_update().get(pk=appointment_id)
    if not appointment.overdue or appointment.reminded_at:
        return False
    MessageService.send_notification(
        '访客待签离', '有访客超过预计离场时间，请到访客预约核对。', 'system',
        user_ids=[appointment.host_id, appointment.created_by_id],
        related_object_type='visitor_appointment', related_object_id=appointment.pk,
        action_url='/oa/visitors/',
    )
    appointment.reminded_at = timezone.now()
    appointment.save(update_fields=['reminded_at'])
    return True
