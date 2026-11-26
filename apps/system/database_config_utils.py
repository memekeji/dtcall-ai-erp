import re


DEFAULT_MYSQL_INIT_COMMAND = "SET sql_mode='STRICT_TRANS_TABLES'"


def _strip_wrapping_quotes(value):
    normalized = str(value or '').strip()
    while normalized:
        stripped = normalized.strip().rstrip(';').strip()
        if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in {"'", '"'}:
            normalized = stripped[1:-1]
            continue
        return stripped
    return ''


def _normalize_sql_mode_assignment(value):
    match = re.match(
        r'^(?:set\s+)?(?:(session)\s+)?sql_mode\s*=\s*(.+)$',
        value,
        flags=re.IGNORECASE,
    )
    if not match:
        return ''

    prefix = 'SET SESSION' if match.group(1) else 'SET'
    sql_mode = _strip_wrapping_quotes(match.group(2))
    if not sql_mode:
        return DEFAULT_MYSQL_INIT_COMMAND
    escaped = sql_mode.replace("'", "\\'")
    return f"{prefix} sql_mode='{escaped}'"


def normalize_mysql_init_command(value):
    normalized = _strip_wrapping_quotes(value)

    if not normalized:
        return DEFAULT_MYSQL_INIT_COMMAND

    sql_mode_assignment = _normalize_sql_mode_assignment(normalized)
    if sql_mode_assignment:
        return sql_mode_assignment

    lowered = normalized.lower()
    if lowered.startswith('set '):
        return normalized

    escaped = _strip_wrapping_quotes(normalized).replace("'", "\\'")
    if not escaped:
        return DEFAULT_MYSQL_INIT_COMMAND
    return f"SET sql_mode='{escaped}'"
