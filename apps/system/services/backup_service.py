import calendar
import hashlib
import os
import shutil
import sqlite3
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, connection, connections
from django.utils import timezone

from apps.system.models import BackupPolicy, SystemBackup


@dataclass(frozen=True)
class BackupCheckResult:
    ok: bool
    message: str


def _local_datetime(value):
    if settings.USE_TZ:
        if timezone.is_naive(value):
            value = timezone.make_aware(value, timezone.get_current_timezone())
        return timezone.localtime(value)
    if timezone.is_aware(value):
        return timezone.make_naive(value, timezone.get_current_timezone())
    return value


def _scheduled_datetime(value):
    if settings.USE_TZ:
        return timezone.make_aware(value, timezone.get_current_timezone())
    return value


def calculate_due_slot(policy, now=None):
    """Return the latest scheduled slot that is not later than now."""
    now = _local_datetime(now or timezone.now())

    if policy.interval == 'daily':
        candidate = datetime.combine(now.date(), datetime.min.time()).replace(
            hour=policy.hour, minute=policy.minute
        )
        candidate = _scheduled_datetime(candidate)
        return candidate if candidate <= now else candidate - timedelta(days=1)

    if policy.interval == 'weekly':
        # Policy uses 0=Sunday; Python uses 0=Monday.
        target_weekday = (policy.week_day - 1) % 7
        days_back = (now.weekday() - target_weekday) % 7
        target_date = now.date() - timedelta(days=days_back)
        candidate = _scheduled_datetime(
            datetime.combine(target_date, datetime.min.time()).replace(
                hour=policy.hour, minute=policy.minute
            )
        )
        return candidate if candidate <= now else candidate - timedelta(days=7)

    if policy.interval == 'monthly':
        def in_month(year, month):
            day = min(policy.month_day, calendar.monthrange(year, month)[1])
            return _scheduled_datetime(
                datetime(year, month, day, policy.hour, policy.minute)
            )

        candidate = in_month(now.year, now.month)
        if candidate <= now:
            return candidate
        previous_month = now.month - 1 or 12
        previous_year = now.year - 1 if now.month == 1 else now.year
        return in_month(previous_year, previous_month)

    raise ValueError(f'不支持的备份周期：{policy.interval}')


class BackupService:
    def _backup_root(self):
        root = Path(settings.MEDIA_ROOT).resolve() / 'backups'
        root.mkdir(parents=True, exist_ok=True)
        return root

    def resolve_path(self, backup):
        media_root = Path(settings.MEDIA_ROOT).resolve()
        full_path = (media_root / backup.file_path).resolve()
        if media_root not in full_path.parents:
            raise ValueError('备份文件路径不安全')
        return full_path

    @staticmethod
    def _checksum(path):
        digest = hashlib.sha256()
        with open(path, 'rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _database_vendor():
        return connection.vendor

    def _extension(self):
        return '.sqlite3' if self._database_vendor() == 'sqlite' else '.dump'

    def _default_dump(self, target_path):
        db_config = settings.DATABASES['default']
        if self._database_vendor() == 'sqlite':
            source = sqlite3.connect(str(db_config['NAME']))
            destination = sqlite3.connect(str(target_path))
            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()
            return

        if self._database_vendor() != 'postgresql':
            raise RuntimeError(f'暂不支持数据库类型：{self._database_vendor()}')

        command = [
            'pg_dump', '--format=custom', '--no-owner', '--no-privileges',
            '--file', str(target_path), '--host', db_config.get('HOST') or '127.0.0.1',
            '--port', str(db_config.get('PORT') or 5432), '--username', db_config['USER'],
            db_config['NAME'],
        ]
        schema = self._postgres_schema(db_config)
        if schema:
            command[1:1] = ['--schema', schema]
        env = os.environ.copy()
        env['PGPASSWORD'] = db_config.get('PASSWORD', '')
        subprocess.run(command, env=env, check=True, capture_output=True, text=True)

    @staticmethod
    def _postgres_schema(db_config):
        options = (db_config.get('OPTIONS') or {}).get('options', '')
        marker = 'search_path='
        if marker not in options:
            return None
        return options.split(marker, 1)[1].split()[0].split(',')[0]

    def create_backup(
        self,
        *,
        name,
        creator=None,
        backup_type='full',
        description='',
        policy=None,
        scheduled_for=None,
        dump_executor=None,
        apply_retention=True,
    ):
        if backup_type != 'full':
            raise ValueError('当前仅支持可验证的完整备份')

        now = timezone.now()
        local_now = _local_datetime(now)
        timestamp = local_now.strftime('%Y%m%d_%H%M%S_%f')
        relative_path = Path('backups') / local_now.strftime('%Y%m%d') / (
            f'{timestamp}_{policy.pk if policy else "manual"}{self._extension()}'
        )
        backup = SystemBackup.objects.create(
            name=name,
            backup_type=backup_type,
            file_path=str(relative_path).replace('\\', '/'),
            description=description,
            creator=creator,
            policy=policy,
            scheduled_for=scheduled_for,
            status='running',
        )
        final_path = self.resolve_path(backup)
        temporary_path = Path(f'{final_path}.tmp')
        final_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            if temporary_path.exists():
                temporary_path.unlink()
            (dump_executor or self._default_dump)(temporary_path)
            if not temporary_path.exists() or temporary_path.stat().st_size == 0:
                raise RuntimeError('备份程序未生成有效文件')
            checksum = self._checksum(temporary_path)
            os.replace(temporary_path, final_path)
            backup.file_size = final_path.stat().st_size
            backup.checksum_sha256 = checksum
            backup.status = 'completed'
            backup.verification_status = 'verified'
            backup.completed_at = timezone.now()
            backup.verified_at = backup.completed_at
            backup.error_message = ''
            backup.save(update_fields=[
                'file_size', 'checksum_sha256', 'status', 'verification_status',
                'completed_at', 'verified_at', 'error_message',
            ])
            if policy and apply_retention:
                self.cleanup_retention(policy)
            return backup
        except Exception as exc:
            if temporary_path.exists():
                temporary_path.unlink()
            backup.status = 'failed'
            backup.verification_status = 'failed'
            backup.error_message = str(exc)
            backup.completed_at = timezone.now()
            backup.save(update_fields=[
                'status', 'verification_status', 'error_message', 'completed_at'
            ])
            raise

    def verify_backup(self, backup):
        path = self.resolve_path(backup)
        try:
            if not path.exists() or path.stat().st_size == 0:
                raise RuntimeError('备份文件不存在或为空')
            actual = self._checksum(path)
            if backup.checksum_sha256 and actual != backup.checksum_sha256:
                raise RuntimeError('SHA-256 校验失败，文件可能已损坏或被修改')
            self._validate_native_format(path)
        except Exception as exc:
            backup.verification_status = 'failed'
            backup.error_message = str(exc)
            backup.verified_at = timezone.now()
            backup.save(update_fields=['verification_status', 'error_message', 'verified_at'])
            return BackupCheckResult(False, str(exc))

        backup.verification_status = 'verified'
        backup.checksum_sha256 = actual
        backup.file_size = path.stat().st_size
        backup.status = 'completed'
        backup.error_message = ''
        backup.verified_at = timezone.now()
        backup.save(update_fields=[
            'verification_status', 'checksum_sha256', 'file_size', 'status',
            'error_message', 'verified_at',
        ])
        return BackupCheckResult(True, '文件哈希与数据库格式校验通过')

    def _validate_native_format(self, path):
        if path.suffix == '.sqlite3':
            database = sqlite3.connect(str(path))
            try:
                result = database.execute('PRAGMA integrity_check').fetchone()[0]
            finally:
                database.close()
            if result != 'ok':
                raise RuntimeError(f'SQLite 完整性校验失败：{result}')
            return
        subprocess.run(
            ['pg_restore', '--list', str(path)], check=True,
            capture_output=True, text=True,
        )

    def run_restore_drill(self, backup):
        verification = self.verify_backup(backup)
        if not verification.ok:
            backup.drill_status = 'failed'
            backup.drill_message = verification.message
        else:
            path = self.resolve_path(backup)
            try:
                if path.suffix == '.sqlite3':
                    with tempfile.TemporaryDirectory(prefix='dtcall-restore-drill-') as temp_dir:
                        isolated = Path(temp_dir) / path.name
                        shutil.copy2(path, isolated)
                        self._validate_native_format(isolated)
                else:
                    self._run_postgres_restore_drill(path)
            except Exception as exc:
                backup.drill_status = 'failed'
                backup.drill_message = str(exc)
            else:
                backup.drill_status = 'passed'
                backup.drill_message = '已在隔离环境完成实际恢复与完整性检查'
        backup.last_drill_at = timezone.now()
        backup.save(update_fields=['drill_status', 'drill_message', 'last_drill_at'])
        return BackupCheckResult(backup.drill_status == 'passed', backup.drill_message)

    def _run_postgres_restore_drill(self, path):
        db_config = settings.DATABASES['default']
        drill_database = f'dtcall_drill_{uuid.uuid4().hex[:12]}'
        common = [
            '--host', db_config.get('HOST') or '127.0.0.1',
            '--port', str(db_config.get('PORT') or 5432),
            '--username', db_config['USER'],
        ]
        env = os.environ.copy()
        env['PGPASSWORD'] = db_config.get('PASSWORD', '')
        subprocess.run(
            ['createdb', *common, '--maintenance-db', 'postgres', drill_database],
            env=env, check=True, capture_output=True, text=True,
        )
        try:
            subprocess.run(
                ['pg_restore', '--exit-on-error', '--no-owner', '--no-privileges',
                 *common, '--dbname', drill_database, str(path)],
                env=env, check=True, capture_output=True, text=True,
            )
            subprocess.run(
                ['psql', *common, '--dbname', drill_database, '--tuples-only',
                 '--command', 'SELECT COUNT(*) FROM information_schema.tables;'],
                env=env, check=True, capture_output=True, text=True,
            )
        finally:
            subprocess.run(
                ['dropdb', *common, '--maintenance-db', 'postgres',
                 '--if-exists', drill_database],
                env=env, check=False, capture_output=True, text=True,
            )

    def cleanup_retention(self, policy):
        keep_count = max(1, policy.keep_count)
        stale = list(policy.backups.filter(status='completed').order_by('-created_at')[keep_count:])
        for backup in stale:
            path = self.resolve_path(backup)
            if path.exists():
                path.unlink()
            backup.delete()
        return len(stale)

    def restore_backup(self, backup):
        verification = self.verify_backup(backup)
        if not verification.ok:
            raise RuntimeError(verification.message)
        path = self.resolve_path(backup)
        db_config = settings.DATABASES['default']

        if self._database_vendor() == 'sqlite':
            connections.close_all()
            source = sqlite3.connect(str(path))
            target = sqlite3.connect(str(db_config['NAME']))
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            return

        command = [
            'pg_restore', '--clean', '--if-exists', '--no-owner', '--no-privileges',
            '--host', db_config.get('HOST') or '127.0.0.1',
            '--port', str(db_config.get('PORT') or 5432), '--username', db_config['USER'],
            '--dbname', db_config['NAME'], str(path),
        ]
        env = os.environ.copy()
        env['PGPASSWORD'] = db_config.get('PASSWORD', '')
        subprocess.run(command, env=env, check=True, capture_output=True, text=True)


def run_due_policy(policy, now=None, service=None):
    service = service or BackupService()
    slot = calculate_due_slot(policy, now)
    if SystemBackup.objects.filter(
        policy=policy,
        scheduled_for=slot,
        status__in=['pending', 'running', 'completed'],
    ).exists():
        return None
    try:
        return service.create_backup(
            name=f'{policy.name}_{_local_datetime(slot).strftime("%Y%m%d_%H%M")}',
            creator=policy.creator,
            backup_type=policy.backup_type,
            description=f'由备份策略“{policy.name}”自动创建',
            policy=policy,
            scheduled_for=slot,
        )
    except IntegrityError:
        # Another scheduler process reserved the same policy slot first.
        return None
