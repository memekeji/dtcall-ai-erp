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
    normalized = _strip_wrapping_quotes(value)
    if not normalized:
        return DEFAULT_MYSQL_INIT_COMMAND

    lowered = normalized.lower()
    prefixes = (
        ('set session sql_mode=', 'SET SESSION sql_mode='),
        ('set sql_mode=', 'SET sql_mode='),
        ('session sql_mode=', 'SET SESSION sql_mode='),
        ('sql_mode=', 'SET sql_mode='),
    )
    for prefix, canonical in prefixes:
        if lowered.startswith(prefix):
            sql_mode = _strip_wrapping_quotes(normalized[len(prefix):])
            if not sql_mode:
                return DEFAULT_MYSQL_INIT_COMMAND
            escaped = sql_mode.replace("'", "\\'")
            return f"{canonical}'{escaped}'"

    escaped = normalized.replace("'", "\\'")
    if not escaped:
        return DEFAULT_MYSQL_INIT_COMMAND
    return f"SET sql_mode='{escaped}'"


def normalize_mysql_init_command(value):
    return _normalize_sql_mode_assignment(value)
