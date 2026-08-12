from datetime import date, datetime, timezone

from django.utils import timezone as django_timezone


def legacy_date_to_date(value):
    """Convert legacy YYYYMMDD values and Unix timestamps to a date."""
    if not value:
        return None

    try:
        raw_value = str(int(value))
    except (TypeError, ValueError):
        return None

    try:
        if len(raw_value) == 8:
            return datetime.strptime(raw_value, '%Y%m%d').date()
        if len(raw_value) in (10, 13):
            timestamp = int(raw_value)
            if len(raw_value) == 13:
                timestamp //= 1000
            return datetime.fromtimestamp(
                timestamp,
                tz=timezone.utc,
            ).astimezone(django_timezone.get_current_timezone()).date()
    except (OverflowError, OSError, ValueError):
        return None
    return None


def date_to_legacy_date(value):
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, date):
        raise ValueError('日期值无效')
    return int(value.strftime('%Y%m%d'))


def format_legacy_date(value):
    parsed_date = legacy_date_to_date(value)
    return parsed_date.strftime('%Y-%m-%d') if parsed_date else ''


def format_legacy_datetime(value):
    """Format legacy Unix timestamps as datetimes in the project timezone."""
    if not value:
        return ''

    try:
        raw_value = str(int(value))
    except (TypeError, ValueError):
        return ''

    if len(raw_value) not in (10, 13):
        return ''

    try:
        timestamp = int(raw_value)
        if len(raw_value) == 13:
            timestamp //= 1000
        return datetime.fromtimestamp(
            timestamp,
            tz=timezone.utc,
        ).astimezone(django_timezone.get_current_timezone()).strftime(
            '%Y-%m-%d %H:%M:%S')
    except (OverflowError, OSError, ValueError):
        return ''
