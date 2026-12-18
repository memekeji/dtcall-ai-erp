import hashlib
import logging
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError, connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder

from apps.system.models import SchemaVersion
from apps.system.services.backup_service import BackupService

logger = logging.getLogger(__name__)
MYSQL_RETRYABLE = {1205, 1213, 2002, 2003, 2006, 2013}


def _retryable_mysql(error):
    return connection.vendor == 'mysql' and error.args and error.args[0] in MYSQL_RETRYABLE


@contextmanager
def migration_lock():
    if connection.vendor == 'sqlite':
        name = str(connection.settings_dict['NAME'])
        if name == ':memory:' or name.startswith('file:memory'):
            yield
            return
        path = Path(name).resolve().with_suffix(Path(name).suffix + '.migration.lock')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a+b') as lock:
            if os.name == 'nt':
                import msvcrt
                for attempt in range(60):
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if attempt == 59:
                            raise CommandError('等待 SQLite 迁移锁超时') from None
                        time.sleep(1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield  # Closing the file releases the process lock.
        return

    with connection.cursor() as cursor:
        if connection.vendor == 'mysql':
            name = 'dtcall:' + hashlib.sha256(str(connection.settings_dict['NAME']).encode()).hexdigest()[:48]
            acquire, release, key = 'SELECT GET_LOCK(%s, 60)', 'SELECT RELEASE_LOCK(%s)', name
        elif connection.vendor == 'postgresql':
            acquire, release, key = 'SELECT pg_try_advisory_lock(%s)', 'SELECT pg_advisory_unlock(%s)', 0x445443414C4C
        else:
            raise CommandError('不支持对当前数据库自动迁移')
        for attempt in range(60 if connection.vendor == 'postgresql' else 1):
            cursor.execute(acquire, [key])
            if cursor.fetchone()[0] == 1:
                break
            if connection.vendor == 'postgresql':
                time.sleep(1)
        else:
            raise CommandError('等待数据库迁移锁超时')
        try:
            yield
        except BaseException:
            # Disconnecting releases the session lock without masking the first failure.
            if connection.vendor == 'mysql':
                connection.close()
            else:
                cursor.execute(release, [key])
            raise
        else:
            cursor.execute(release, [key])


def migration_state():
    executor = MigrationExecutor(connection)
    loader = executor.loader
    loader.check_consistent_history(connection)
    conflicts = loader.detect_conflicts()
    if conflicts:
        raise CommandError(f'存在冲突的数据库迁移：{conflicts}')
    known = set(loader.disk_migrations)
    for migration in loader.replacements.values():
        known.update(migration.replaces)
    app_labels = {config.label for config in apps.get_app_configs() if config.name.startswith('apps.')}
    unknown = sorted(key for key in loader.applied_migrations if key[0] in app_labels and key not in known)
    if unknown:
        raise CommandError(f'当前程序未识别的 DTCall 迁移：{unknown}；禁止自动降级')
    # Hash all active migrations, not the app release or just the last app migrated.
    graph = sorted(loader.graph.nodes)
    version = hashlib.sha256('\n'.join(f'{app}.{name}' for app, name in graph).encode()).hexdigest()
    plan = executor.migration_plan(loader.graph.leaf_nodes())
    if any(backward for _, backward in plan):
        raise CommandError('启动时不允许回退数据库迁移')
    tables = set(connection.introspection.table_names())
    internal = {'django_migrations', 'dtcall_migration_checkpoint'}
    if plan and not loader.applied_migrations and tables - internal:
        raise CommandError('已有表但缺少 Django 迁移记录；请先核对并修复迁移历史')
    return version, bool(plan), bool(tables - internal)


def backup_schema():
    # Do not store pre-migration backups under the public media tree.
    root = Path(os.environ.get('DTCALL_SCHEMA_BACKUP_DIR') or Path(settings.BASE_DIR) / 'backups' / 'pre_migration').resolve()
    media = Path(settings.MEDIA_ROOT).resolve()
    if root == media or media in root.parents:
        raise CommandError('迁移备份目录不能位于媒体目录内')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    service = BackupService()
    suffix = service._extension()
    fd, filename = tempfile.mkstemp(prefix='schema-', suffix=suffix + '.partial', dir=root)
    os.close(fd)
    temporary = Path(filename)
    try:
        service._default_dump(temporary)
        if temporary.stat().st_size == 0:
            raise CommandError('迁移前备份文件为空')
        service._validate_native_format(temporary, suffix)
        final = temporary.with_suffix('')
        temporary.replace(final)
        logger.warning('迁移前数据库备份已验证：%s', final)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def repair_known_mysql_drift():
    if connection.vendor != 'mysql':
        return
    from apps.department.schema_repair import inspect_department_schema

    applied = MigrationRecorder(connection).applied_migrations()
    if ('department', '0002_initial') in applied:
        status = inspect_department_schema(connection)
        recorded = ('department', '0003_department_normalized_name_unique') in applied
        if (recorded and not status.complete) or (not recorded and status.column_present):
            call_command('repair_department_schema', record_migration=True)
    if ('finance', '0006_payment_customer_id_payment_order_id_and_more') in applied and (
        'approval', '0008_approval_approval_business_record_uniq'
    ) in applied:
        call_command('repair_finance_expense_schema', record_migration=True)


def _prepare_schema_once(backup_done):
    with migration_lock():
        version, pending, existing = migration_state()
        if pending:
            if existing:
                if not backup_done:
                    backup_schema()
                    backup_done.append(True)
                repair_known_mysql_drift()
            command = 'migrate_idempotent' if connection.vendor == 'mysql' else 'migrate'
            call_command(command, interactive=False)
            version, remaining, _ = migration_state()
            if remaining:
                raise CommandError('数据库仍有未完成迁移')
        if pending or not SchemaVersion.objects.filter(pk=1, version=version).exists():
            from apps.system.database_setup import _schema_gaps
            missing_tables, missing_columns = _schema_gaps(connection)
            if missing_tables or missing_columns:
                raise CommandError(f'数据库结构检查未通过：缺少表 {missing_tables}，缺少列 {missing_columns}')
            if not pending:
                # Reconcile an older installation, or a rerun after a failed post_migrate hook.
                from apps.system.database_setup import initialize_system_seed_data
                initialize_system_seed_data(force=True)
            SchemaVersion.objects.update_or_create(pk=1, defaults={'version': version})
        return pending


def prepare_schema(*, apply=True):
    if not apply:
        version, pending, _ = migration_state()
        if pending:
            raise CommandError('数据库尚有未完成迁移；请先在 Web worker 外运行 python manage.py prepare_database')
        from apps.system.database_setup import _schema_gaps
        missing_tables, missing_columns = _schema_gaps(connection)
        if missing_tables or missing_columns:
            raise CommandError(f'数据库结构检查未通过：缺少表 {missing_tables}，缺少列 {missing_columns}')
        if not SchemaVersion.objects.filter(pk=1, version=version).exists():
            raise CommandError('数据库尚未准备好；请先在 Web worker 外运行 python manage.py prepare_database')
        return False
    backup_done = []
    for attempt in range(3):
        try:
            return _prepare_schema_once(backup_done)
        except OperationalError as error:
            if not _retryable_mysql(error) or attempt == 2:
                raise
            connection.close()
            logger.warning('MySQL migration temporarily unavailable (code=%s); rechecking after retry %s/2',
                           error.args[0], attempt + 1)
            time.sleep(2 ** attempt)
