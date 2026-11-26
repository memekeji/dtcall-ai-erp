import os
import logging
import time
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.utils import load_backend
from django.db.migrations.executor import MigrationExecutor

logger = logging.getLogger(__name__)

SETUP_PATH = '/setup/database/'
BASE_DIR = Path(settings.BASE_DIR)
ENV_PATH = BASE_DIR / '.env'
STATE_TTL_SECONDS = 60
ADMIN_CHECK_TTL_SECONDS = 60

DATABASE_ENGINE_ALIASES = {
    'sqlite': 'django.db.backends.sqlite3',
    'sqlite3': 'django.db.backends.sqlite3',
    'postgres': 'django.db.backends.postgresql',
    'postgresql': 'django.db.backends.postgresql',
    'pgsql': 'django.db.backends.postgresql',
    'psql': 'django.db.backends.postgresql',
    'mysql': 'django.db.backends.mysql',
    'mariadb': 'django.db.backends.mysql',
}

DATABASE_URL_EXAMPLES = {
    'postgresql://user:password@127.0.0.1:5432/dtcall',
    'mysql://user:password@127.0.0.1:3306/dtcall',
}

_state_cache = {
    'checked_at': 0.0,
    'state': None,
    'admin_checked_at': 0.0,
    'has_initial_admin': None,
}


@dataclass
class DatabaseState:
    can_connect: bool
    has_tables: bool
    reason: str = ''
    missing_tables: tuple = ()
    missing_columns: dict = field(default_factory=dict)

    @property
    def is_schema_complete(self):
        return (
            self.can_connect
            and self.has_tables
            and not self.missing_tables
            and not self.missing_columns
        )

    @property
    def needs_setup(self):
        return not self.is_schema_complete

    @property
    def is_locked(self):
        return self.is_schema_complete


class _MigrationProgressOutput(StringIO):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.pending = ''

    def write(self, value):
        written = super().write(value)
        self.pending += value
        while '\n' in self.pending:
            line, self.pending = self.pending.split('\n', 1)
            if line.strip():
                self.callback(line.strip())
        return written

    def flush(self):
        if self.pending.strip():
            self.callback(self.pending.strip())
            self.pending = ''
        super().flush()


def resolve_database_engine(value):
    engine = (value or '').strip()
    if not engine:
        return ''
    normalized = engine.lower()
    if normalized in DATABASE_ENGINE_ALIASES:
        return DATABASE_ENGINE_ALIASES[normalized]
    if engine.startswith('django.db.backends.'):
        return engine
    raise ValueError('不支持的数据库类型')


def build_database_config(data):
    raw_engine = (data.get('DATABASE_ENGINE') or 'postgresql').strip()
    engine = resolve_database_engine(raw_engine)
    database_url = (data.get('DATABASE_URL') or '').strip()
    if database_url and engine != 'django.db.backends.sqlite3':
        if database_url in DATABASE_URL_EXAMPLES:
            raise ValueError('DATABASE_URL仍是示例值，请清空后使用下方分项配置，或填写真实连接串。')
        config = _database_config_from_url(database_url)
        if engine and config['ENGINE'] != engine:
            raise ValueError(
                'DATABASE_URL已填写并会优先使用，但它的数据库类型与下方选择不一致；'
                '请清空DATABASE_URL或改成匹配的连接串。'
            )
        return config

    name = (data.get('DATABASE_NAME') or '').strip()
    if engine == 'django.db.backends.sqlite3':
        db_name = name or 'db.sqlite3'
        db_path = Path(db_name)
        if db_name != ':memory:' and not db_path.is_absolute():
            db_name = str(BASE_DIR / db_path)
        _ensure_sqlite_parent(db_name)
        return {
            'ENGINE': engine,
            'NAME': db_name,
        }

    default_port = '3306' if engine == 'django.db.backends.mysql' else '5432'
    config = {
        'ENGINE': engine,
        'NAME': name or 'dtcall',
        'USER': (data.get('DATABASE_USER') or '').strip(),
        'PASSWORD': (data.get('DATABASE_PASSWORD') or '').strip(),
        'HOST': (data.get('DATABASE_HOST') or '127.0.0.1').strip(),
        'PORT': (data.get('DATABASE_PORT') or default_port).strip(),
        'CONN_MAX_AGE': _int_value(
            data.get('DATABASE_CONN_MAX_AGE'), 1800, '连接复用'),
        'CONN_HEALTH_CHECKS': _as_bool(
            data.get('DATABASE_CONN_HEALTH_CHECKS'), True),
    }
    options = {}
    connect_timeout = _int_value(
        data.get('DATABASE_CONNECT_TIMEOUT'), 10, '连接超时')
    if connect_timeout:
        options['connect_timeout'] = connect_timeout
    if engine == 'django.db.backends.mysql':
        options['charset'] = (data.get('MYSQL_CHARSET') or 'utf8mb4').strip()
    if options:
        config['OPTIONS'] = options
    return config


def test_database_config(config):
    wrapper = None
    try:
        engine = (config.get('ENGINE') or '').strip()
        if not engine:
            raise ValueError('数据库类型不能为空')
        backend = load_backend(config['ENGINE'])
        wrapper = backend.DatabaseWrapper(
            _complete_database_config(config),
            alias='setup_validation',
        )
        wrapper.ensure_connection()
        with wrapper.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    finally:
        if wrapper is not None:
            wrapper.close()


def get_database_state(force=False, verify_schema=True):
    if not has_explicit_database_config():
        return DatabaseState(
            can_connect=False,
            has_tables=False,
            reason='未配置数据库连接',
        )

    now = time.monotonic()
    cached = _state_cache['state']
    if (
        not force
        and cached is not None
        and now - _state_cache['checked_at'] < STATE_TTL_SECONDS
    ):
        return cached

    try:
        connection = connections[DEFAULT_DB_ALIAS]
        connection.ensure_connection()
        tables = connection.introspection.table_names()
        if verify_schema:
            missing_tables, missing_columns = _schema_gaps(connection, tables)
        else:
            user_table = get_user_model()._meta.db_table.lower()
            existing_tables = {table_name.lower() for table_name in tables}
            missing_tables = () if user_table in existing_tables else (user_table,)
            missing_columns = {}
        state = DatabaseState(
            can_connect=True,
            has_tables=bool(tables),
            missing_tables=missing_tables,
            missing_columns=missing_columns,
        )
    except Exception as exc:
        connections.close_all()
        state = DatabaseState(
            can_connect=False,
            has_tables=False,
            reason=str(exc),
        )

    _state_cache['checked_at'] = now
    _state_cache['state'] = state
    return state


def save_database_environment(form_data):
    engine = resolve_database_engine(
        (form_data.get('DATABASE_ENGINE') or 'postgresql').strip())
    is_sqlite = engine == 'django.db.backends.sqlite3'
    sqlite_name = (form_data.get('DATABASE_NAME') or '').strip() or 'db.sqlite3'
    updates = {
        # 初始化页仅使用分项连接信息，避免历史 DATABASE_URL 覆盖用户输入。
        'DATABASE_URL': '',
        'DATABASE_ENGINE': (form_data.get('DATABASE_ENGINE') or '').strip(),
        'DATABASE_HOST': '' if is_sqlite else (
            form_data.get('DATABASE_HOST') or '').strip(),
        'DATABASE_PORT': '' if is_sqlite else (
            form_data.get('DATABASE_PORT') or '').strip(),
        'DATABASE_NAME': sqlite_name if is_sqlite else (
            form_data.get('DATABASE_NAME') or '').strip(),
        'DATABASE_USER': '' if is_sqlite else (
            form_data.get('DATABASE_USER') or '').strip(),
        'DATABASE_PASSWORD': '' if is_sqlite else (
            form_data.get('DATABASE_PASSWORD') or '').strip(),
        'DATABASE_CONN_MAX_AGE': '0' if is_sqlite else '1800',
        'DATABASE_CONN_HEALTH_CHECKS': 'False' if is_sqlite else 'True',
        'DATABASE_CONNECT_TIMEOUT': '' if is_sqlite else '10',
        'MYSQL_CHARSET': '' if is_sqlite else 'utf8mb4',
        # 使用数据库服务端默认 sql_mode，避免兼容模式数据库拒绝固定值。
        'MYSQL_INIT_COMMAND': '',
        'AUTO_MIGRATE_ON_STARTUP': 'True',
    }
    _write_env(updates)
    os.environ.update(updates)


def apply_database_config(config):
    complete_config = _complete_database_config(config)
    settings.DATABASES[DEFAULT_DB_ALIAS] = complete_config
    connections.databases[DEFAULT_DB_ALIAS] = complete_config
    connections.close_all()
    _clear_state_cache()


def run_base_migrations(progress_callback=None):
    state = get_database_state(force=True)
    if state.is_schema_complete:
        return state

    output = (
        _MigrationProgressOutput(progress_callback)
        if progress_callback else StringIO()
    )
    try:
        with redirect_stdout(output), redirect_stderr(output):
            call_command(
                'migrate',
                interactive=False,
                run_syncdb=True,
                fake_initial=True,
                verbosity=1 if progress_callback else 0,
                stdout=output,
                stderr=output,
            )
    except Exception:
        # 已有业务库缺少迁移记录时，标准迁移可能因现存表而中断；
        # 此时先按当前迁移模型补齐缺失结构，再重新校验。
        _repair_schema_gaps()
        repaired_state = get_database_state(force=True)
        if repaired_state.is_schema_complete:
            return repaired_state
        raise

    migrated_state = get_database_state(force=True)
    if not migrated_state.is_schema_complete:
        _repair_schema_gaps()
    _clear_state_cache()
    return get_database_state(force=True)


def initialize_system_seed_data(force=False):
    """Keep menu, permission, and default role data recoverable on every startup."""
    if not force:
        from apps.user.models import Menu
        if Menu.objects.exists():
            return False

    for command_name in ('init_permissions', 'init_menus'):
        call_command(command_name, verbosity=0)
    return True


def initialize_database_on_startup():
    """Apply migrations once before Gunicorn/ASGI starts serving requests."""
    if os.environ.get('AUTO_MIGRATE_ON_STARTUP', 'True').strip().lower() not in (
        '1', 'true', 'yes', 'on'
    ):
        return False
    if os.environ.get('DTCALL_SKIP_STARTUP_MIGRATE', '').strip() == '1':
        return False
    if not has_explicit_database_config():
        return False

    fcntl = None
    try:
        lock_path = BASE_DIR / 'runtime' / 'startup-migration.lock'
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open('a+', encoding='utf-8') as lock_file:
            try:
                import fcntl as _fcntl
                fcntl = _fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            except ImportError:
                pass
            try:
                state = get_database_state(force=True)
                migrated = False
                if state.needs_setup:
                    run_base_migrations()
                    migrated = True
                initialize_system_seed_data()
                return migrated
            finally:
                if fcntl is not None:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    except Exception:
        logger.warning(
            '启动时数据库迁移未完成，继续启动以便初始化页面处理数据库配置。',
            exc_info=True,
        )
        return False


def current_form_values():
    engine = os.environ.get('DATABASE_ENGINE', 'postgresql') or 'postgresql'
    is_sqlite = resolve_database_engine(engine) == 'django.db.backends.sqlite3'
    return {
        'DATABASE_ENGINE': engine,
        'DATABASE_HOST': os.environ.get('DATABASE_HOST', ''),
        'DATABASE_PORT': os.environ.get('DATABASE_PORT', ''),
        'DATABASE_NAME': os.environ.get(
            'DATABASE_NAME', 'db.sqlite3' if is_sqlite else 'dtcall'
        ) or ('db.sqlite3' if is_sqlite else 'dtcall'),
        'DATABASE_USER': os.environ.get('DATABASE_USER', ''),
        'DATABASE_PASSWORD': os.environ.get('DATABASE_PASSWORD', ''),
        'ADMIN_USERNAME': '',
        'ADMIN_NAME': '',
        'ADMIN_EMAIL': '',
        'ADMIN_PASSWORD': '',
        'ADMIN_PASSWORD_CONFIRM': '',
    }


def has_explicit_database_config():
    return any(
        os.environ.get(name, '').strip()
        for name in (
            'DATABASE_URL',
            'DATABASE_ENGINE',
            'DATABASE_TYPE',
            'DB_ENGINE',
            'DATABASE_HOST',
        )
    )


def is_setup_path(path):
    return path.startswith(SETUP_PATH)


def has_initial_admin():
    now = time.monotonic()
    cached = _state_cache['has_initial_admin']
    if (
        cached is not None
        and now - _state_cache['admin_checked_at'] < ADMIN_CHECK_TTL_SECONDS
    ):
        return cached

    try:
        exists = _admin_queryset().exists()
    except Exception:
        exists = False

    if exists:
        _state_cache['admin_checked_at'] = now
        _state_cache['has_initial_admin'] = True
    else:
        _state_cache['admin_checked_at'] = 0.0
        _state_cache['has_initial_admin'] = None
    return exists


def create_initial_admin(form_data):
    values = normalize_admin_form_data(form_data)
    _validate_initial_admin(values)

    User = get_user_model()
    admin_user = User(
        username=values['ADMIN_USERNAME'],
        name=values['ADMIN_NAME'] or values['ADMIN_USERNAME'],
        email=values['ADMIN_EMAIL'],
        is_staff=True,
        is_superuser=True,
        is_active=True,
        status=1,
    )
    encoded_password = make_password(values['ADMIN_PASSWORD'])
    admin_user.password = encoded_password
    admin_user.pwd = encoded_password
    admin_user.save()
    _clear_state_cache()
    return admin_user


def normalize_admin_form_data(form_data):
    return {
        'ADMIN_USERNAME': (form_data.get('ADMIN_USERNAME') or '').strip(),
        'ADMIN_NAME': (form_data.get('ADMIN_NAME') or '').strip(),
        'ADMIN_EMAIL': (form_data.get('ADMIN_EMAIL') or '').strip(),
        'ADMIN_PASSWORD': form_data.get('ADMIN_PASSWORD') or '',
        'ADMIN_PASSWORD_CONFIRM': form_data.get('ADMIN_PASSWORD_CONFIRM') or '',
    }


def validate_initial_admin_input(form_data):
    values = normalize_admin_form_data(form_data)
    _validate_initial_admin_fields(values)


def _validate_initial_admin(values):
    _validate_initial_admin_fields(values)

    username = values['ADMIN_USERNAME']
    # The cached setup status can outlive a test database flush or an external
    # administrator change. Creation must validate against the current table.
    if _admin_queryset().exists():
        raise ValueError('系统已存在可用管理员账号，无需重复创建。')
    if _user_exists(username):
        raise ValueError('管理员账号已存在，请更换用户名')


def _validate_initial_admin_fields(values):
    username = values['ADMIN_USERNAME']
    password = values['ADMIN_PASSWORD']
    password_confirm = values['ADMIN_PASSWORD_CONFIRM']

    if not username:
        raise ValueError('管理员账号不能为空')
    if not password:
        raise ValueError('管理员密码不能为空')
    if len(password) < 8:
        raise ValueError('管理员密码长度不能少于8位')
    if password != password_confirm:
        raise ValueError('管理员密码与确认密码不一致')


def _write_env(updates):
    lines = []
    seen = set()
    if ENV_PATH.exists():
        lines = ENV_PATH.read_text(encoding='utf-8').splitlines()

    output = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith('#') or '=' not in line:
            output.append(line)
            continue
        key = line.split('=', 1)[0].strip()
        if key in updates:
            output.append(f'{key}={_env_value(updates[key])}')
            seen.add(key)
        else:
            output.append(line)

    missing = [key for key in updates if key not in seen]
    if missing and output and output[-1].strip():
        output.append('')
    for key in missing:
        output.append(f'{key}={_env_value(updates[key])}')

    ENV_PATH.write_text('\n'.join(output) + '\n', encoding='utf-8')


def _database_config_from_url(database_url):
    parsed = urlparse(database_url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError('DATABASE_URL格式不正确，请填写类似 mysql://user:password@host:3306/dbname 的连接串。')
    engine = resolve_database_engine(parsed.scheme.split('+', 1)[0])
    if engine == 'django.db.backends.sqlite3':
        db_name = unquote(parsed.path.lstrip('/')) or 'db.sqlite3'
        db_path = Path(db_name)
        if db_name != ':memory:' and not db_path.is_absolute():
            db_name = str(BASE_DIR / db_path)
        _ensure_sqlite_parent(db_name)
        return {
            'ENGINE': engine,
            'NAME': db_name,
        }

    config = {
        'ENGINE': engine,
        'NAME': unquote(parsed.path.lstrip('/')) or 'dtcall',
        'USER': unquote(parsed.username or ''),
        'PASSWORD': unquote(parsed.password or ''),
        'HOST': parsed.hostname or '127.0.0.1',
        'PORT': str(parsed.port or (
            3306 if engine == 'django.db.backends.mysql' else 5432)),
        'CONN_MAX_AGE': _int_value(
            os.environ.get('DATABASE_CONN_MAX_AGE'), 1800, '连接复用'),
        'CONN_HEALTH_CHECKS': True,
    }
    options = dict(parse_qsl(parsed.query))
    options.pop('init_command', None)
    if engine == 'django.db.backends.mysql':
        options.setdefault('charset', os.environ.get('MYSQL_CHARSET', 'utf8mb4'))
    if options:
        config['OPTIONS'] = options
    return config


def _schema_gaps(connection, table_names=None):
    models_by_table = _migration_models_by_table(connection)
    available_tables = {
        table_name.lower(): table_name
        for table_name in (table_names or connection.introspection.table_names())
    }
    missing_tables = []
    missing_columns = {}

    for normalized_table, model in models_by_table.items():
        actual_table = available_tables.get(normalized_table)
        if actual_table is None:
            missing_tables.append(model._meta.db_table)
            continue

        available_columns = _table_columns(connection, actual_table)
        expected_columns = {
            field.column.lower()
            for field in model._meta.local_fields
            if field.column
        }
        absent_columns = sorted(expected_columns - available_columns)
        if absent_columns:
            missing_columns[model._meta.db_table] = tuple(absent_columns)

    return tuple(sorted(missing_tables)), missing_columns


def _repair_schema_gaps():
    connection = connections[DEFAULT_DB_ALIAS]
    connection.ensure_connection()
    models_by_table = _migration_models_by_table(connection)

    # 先创建整表，再处理仅缺少字段的表。每次都重新读取表名，避免模型的
    # 多对多关系表已由 create_model 一并创建后被重复创建。
    with connection.schema_editor() as schema_editor:
        for model in models_by_table.values():
            table_names = {
                table_name.lower()
                for table_name in connection.introspection.table_names()
            }
            if model._meta.db_table.lower() not in table_names:
                many_to_many = model._meta.local_many_to_many
                existing_auto_created_tables = {
                    field.remote_field.through._meta.db_table.lower()
                    for field in many_to_many
                    if field.remote_field.through._meta.auto_created
                    and field.remote_field.through._meta.db_table.lower() in table_names
                }
                if existing_auto_created_tables:
                    model._meta.local_many_to_many = [
                        field for field in many_to_many
                        if field.remote_field.through._meta.db_table.lower()
                        not in existing_auto_created_tables
                    ]
                try:
                    schema_editor.create_model(model)
                finally:
                    if existing_auto_created_tables:
                        model._meta.local_many_to_many = many_to_many

        for model in models_by_table.values():
            table_names = {
                table_name.lower(): table_name
                for table_name in connection.introspection.table_names()
            }
            actual_table = table_names.get(model._meta.db_table.lower())
            if actual_table is None:
                continue
            available_columns = _table_columns(connection, actual_table)
            for field in model._meta.local_fields:
                if field.column and field.column.lower() not in available_columns:
                    schema_editor.add_field(model, field)
                    available_columns.add(field.column.lower())


def _migration_models_by_table(connection):
    executor = MigrationExecutor(connection)
    targets = executor.loader.graph.leaf_nodes()
    project_state = executor.loader.project_state(nodes=targets)
    models_by_table = {}
    for model in project_state.apps.get_models(include_auto_created=True):
        options = model._meta
        if not options.can_migrate(connection.alias) or not options.db_table:
            continue
        models_by_table.setdefault(options.db_table.lower(), model)
    return models_by_table


def _table_columns(connection, table_name):
    with connection.cursor() as cursor:
        description = connection.introspection.get_table_description(cursor, table_name)
    return {column.name.lower() for column in description}


def _as_bool(value, default=False):
    if value is None or value == '':
        return default
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def _int_value(value, default, label):
    if value is None or str(value).strip() == '':
        return default
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{label}必须是整数') from exc


def _env_value(value):
    return str(value).replace('\r', ' ').replace('\n', ' ').strip()


def _ensure_sqlite_parent(db_name):
    if db_name == ':memory:':
        return
    Path(db_name).expanduser().parent.mkdir(parents=True, exist_ok=True)


def _complete_database_config(config):
    complete = {
        'ATOMIC_REQUESTS': False,
        'AUTOCOMMIT': True,
        'CONN_HEALTH_CHECKS': False,
        'CONN_MAX_AGE': 0,
        'ENGINE': '',
        'HOST': '',
        'NAME': '',
        'OPTIONS': {},
        'PASSWORD': '',
        'PORT': '',
        'TEST': {
            'CHARSET': None,
            'COLLATION': None,
            'MIGRATE': True,
            'MIRROR': None,
            'NAME': None,
        },
        'TIME_ZONE': None,
        'USER': '',
    }
    complete.update(config)
    complete['OPTIONS'] = dict(config.get('OPTIONS') or {})
    test_config = dict(complete['TEST'] or {})
    for key, value in {
        'CHARSET': None,
        'COLLATION': None,
        'MIGRATE': True,
        'MIRROR': None,
        'NAME': None,
    }.items():
        test_config.setdefault(key, value)
    complete['TEST'] = test_config
    return complete


def _clear_state_cache():
    _state_cache['checked_at'] = 0.0
    _state_cache['state'] = None
    _state_cache['admin_checked_at'] = 0.0
    _state_cache['has_initial_admin'] = None


def _admin_queryset():
    User = get_user_model()
    queryset = User.objects.filter(is_superuser=True)
    if hasattr(User, 'status'):
        queryset = queryset.filter(status=1)
    return queryset


def _user_exists(username):
    User = get_user_model()
    return User.objects.filter(username=username).exists()
