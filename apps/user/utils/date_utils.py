from datetime import date, datetime, time, timezone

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
        if len(raw_value.lstrip('-')) in (9, 10, 13):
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


def current_timestamp():
    """Return the canonical UTC Unix timestamp used by legacy integer fields."""
    return int(datetime.now(timezone.utc).timestamp())


def date_to_timestamp(value):
    """Store a date-only value as local midnight represented by UTC Unix seconds."""
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, date):
        raise ValueError('日期值无效')

    local_midnight = datetime.combine(value, time.min)
    local_midnight = django_timezone.make_aware(
        local_midnight,
        django_timezone.get_current_timezone(),
    )
    return int(local_midnight.astimezone(timezone.utc).timestamp())


def date_to_legacy_date(value):
    """Backward-compatible name for the canonical employee date conversion."""
    return date_to_timestamp(value)


def normalize_legacy_timestamp(value):
    """Normalize compact dates and millisecond timestamps to Unix seconds."""
    if not value:
        return 0

    try:
        raw_value = str(int(value))
    except (TypeError, ValueError):
        return value

    if len(raw_value) == 8:
        parsed_date = legacy_date_to_date(raw_value)
        return date_to_timestamp(parsed_date) if parsed_date else int(raw_value)
    if len(raw_value) == 13:
        return int(raw_value) // 1000
    return int(raw_value)


def parse_employee_date(value):
    """Parse browser dates and legacy integer values into a canonical timestamp."""
    raw_value = str(value or '').strip()
    for date_format in ('%Y-%m-%d', '%Y/%m/%d', '%Y%m%d'):
        try:
            return date_to_timestamp(datetime.strptime(raw_value, date_format).date())
        except ValueError:
            continue

    normalized = normalize_legacy_timestamp(raw_value)
    if isinstance(normalized, int) and len(str(normalized)) == 10:
        return normalized
    raise ValueError('请输入有效的入职日期，格式为 YYYY-MM-DD')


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
