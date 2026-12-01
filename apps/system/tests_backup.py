import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.system.models import BackupPolicy, SystemBackup
from apps.system.services.backup_service import (
    BackupService,
    calculate_due_slot,
    run_due_policy,
)


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
    }
]


class BackupScheduleTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='backup-admin', password='test-pass-123', email='backup@example.com'
        )

    def test_daily_policy_uses_latest_due_slot_after_scheduled_minute(self):
        policy = BackupPolicy.objects.create(
            name='每日备份', interval='daily', hour=2, minute=30, creator=self.user
        )
        now = datetime(2026, 7, 22, 8, 45)

        slot = calculate_due_slot(policy, now)

        self.assertEqual(slot.strftime('%Y-%m-%d %H:%M'), '2026-07-22 02:30')

    def test_week_day_zero_means_sunday(self):
        policy = BackupPolicy.objects.create(
            name='周备份', interval='weekly', week_day=0, hour=3, minute=0,
            creator=self.user,
        )
        now = datetime(2026, 7, 22, 8, 45)  # Wednesday

        slot = calculate_due_slot(policy, now)

        self.assertEqual(slot.strftime('%Y-%m-%d %H:%M'), '2026-07-19 03:00')

    def test_policy_slot_cannot_create_duplicate_backup(self):
        policy = BackupPolicy.objects.create(
            name='去重备份', interval='daily', hour=2, minute=0, creator=self.user
        )
        slot = datetime(2026, 7, 22, 2, 0)
        SystemBackup.objects.create(
            name='首个备份', backup_type='full', policy=policy,
            scheduled_for=slot, status='completed', file_path='backups/first.sqlite3',
        )

        with self.assertRaises(Exception):
            SystemBackup.objects.create(
                name='重复备份', backup_type='full', policy=policy,
                scheduled_for=slot, status='pending', file_path='',
            )

    def test_failed_policy_slot_can_be_retried_without_losing_failure_audit(self):
        policy = BackupPolicy.objects.create(
            name='失败重试', interval='daily', hour=2, minute=0, creator=self.user
        )
        slot = datetime(2026, 7, 22, 2, 0)
        failed = SystemBackup.objects.create(
            name='失败尝试', backup_type='full', policy=policy,
            scheduled_for=slot, status='failed', file_path='', error_message='故障',
        )

        retry = SystemBackup.objects.create(
            name='重试任务', backup_type='full', policy=policy,
            scheduled_for=slot, status='pending', file_path='',
        )

        self.assertTrue(SystemBackup.objects.filter(pk=failed.pk).exists())
        self.assertEqual(retry.status, 'pending')


class BackupServiceTests(TestCase):
    def test_mysql_backup_uses_native_dump_and_verifies_sql(self):
        def dump(command, **kwargs):
            target = next(arg.split('=', 1)[1] for arg in command if arg.startswith('--result-file='))
            Path(target).write_bytes(b'-- MySQL dump 10.13\nCREATE TABLE example(id int);\n-- Dump completed on 2026-12-01\n')

        with patch.object(self.service, '_database_vendor', return_value='mysql'), patch(
            'apps.system.services.backup_service.shutil.which', return_value='mysqldump'
        ), patch('apps.system.services.backup_service.subprocess.run', side_effect=dump) as run:
            backup = self.service.create_backup(name='MySQL', creator=self.user)
            self.assertTrue(backup.file_path.endswith('.sql'))
            self.assertTrue(self.service.verify_backup(backup).ok)
            self.assertEqual(run.call_count, 1)
            self.assertIn('--single-transaction', run.call_args.args[0])

    def test_disabled_policy_is_not_run_even_if_scheduler_loaded_old_object(self):
        policy = BackupPolicy.objects.create(name='停用策略', interval='daily')
        BackupPolicy.objects.filter(pk=policy.pk).update(is_active=False)
        with patch.object(self.service, '_default_dump', side_effect=self.sqlite_dump_executor):
            self.assertIsNone(run_due_policy(policy, service=self.service))
        self.assertFalse(policy.backups.exists())

    def setUp(self):
        self.temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)
        self.override = override_settings(MEDIA_ROOT=self.temp_media.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.user = get_user_model().objects.create_superuser(
            username='backup-service-admin', password='test-pass-123',
            email='service@example.com',
        )
        self.service = BackupService()

    @staticmethod
    def sqlite_dump_executor(path):
        connection = sqlite3.connect(path)
        connection.execute('CREATE TABLE probe (id INTEGER PRIMARY KEY, value TEXT)')
        connection.execute("INSERT INTO probe (value) VALUES ('ok')")
        connection.commit()
        connection.close()

    def test_backup_is_atomically_published_with_checksum(self):
        backup = self.service.create_backup(
            name='原子备份', creator=self.user, dump_executor=self.sqlite_dump_executor
        )

        backup.refresh_from_db()
        full_path = os.path.join(self.temp_media.name, backup.file_path)
        self.assertEqual(backup.status, 'completed')
        self.assertTrue(os.path.exists(full_path))
        self.assertFalse(os.path.exists(full_path + '.tmp'))
        with open(full_path, 'rb') as stream:
            self.assertEqual(backup.checksum_sha256, hashlib.sha256(stream.read()).hexdigest())

    def test_backup_failure_is_persisted_and_temp_file_removed(self):
        def failing_executor(path):
            with open(path, 'wb') as stream:
                stream.write(b'partial')
            raise RuntimeError('dump failed')

        with self.assertRaisesMessage(RuntimeError, 'dump failed'):
            self.service.create_backup(
                name='失败备份', creator=self.user, dump_executor=failing_executor
            )

        backup = SystemBackup.objects.get(name='失败备份')
        self.assertEqual(backup.status, 'failed')
        self.assertIn('dump failed', backup.error_message)
        self.assertFalse(any(name.endswith('.tmp') for _, _, files in os.walk(self.temp_media.name) for name in files))

    def test_verification_detects_tampering(self):
        backup = self.service.create_backup(
            name='校验备份', creator=self.user, dump_executor=self.sqlite_dump_executor
        )
        full_path = os.path.join(self.temp_media.name, backup.file_path)
        with open(full_path, 'ab') as stream:
            stream.write(b'tampered')

        result = self.service.verify_backup(backup)

        backup.refresh_from_db()
        self.assertFalse(result.ok)
        self.assertEqual(backup.verification_status, 'failed')
        self.assertIn('SHA-256', backup.error_message)

    def test_retention_removes_old_files_and_records(self):
        policy = BackupPolicy.objects.create(
            name='保留两份', interval='daily', keep_count=2, creator=self.user
        )
        backups = []
        for index in range(3):
            backup = self.service.create_backup(
                name=f'保留测试{index}', creator=self.user, policy=policy,
                scheduled_for=timezone.now() + timezone.timedelta(minutes=index),
                dump_executor=self.sqlite_dump_executor,
                apply_retention=False,
            )
            backups.append(backup)

        self.service.cleanup_retention(policy)

        self.assertFalse(SystemBackup.objects.filter(pk=backups[0].pk).exists())
        self.assertTrue(SystemBackup.objects.filter(pk=backups[1].pk).exists())
        self.assertFalse(os.path.exists(os.path.join(self.temp_media.name, backups[0].file_path)))

    def test_restore_drill_uses_isolated_copy(self):
        backup = self.service.create_backup(
            name='演练备份', creator=self.user, dump_executor=self.sqlite_dump_executor
        )
        original_checksum = backup.checksum_sha256

        result = self.service.run_restore_drill(backup)

        backup.refresh_from_db()
        self.assertTrue(result.ok)
        self.assertIsNotNone(backup.last_drill_at)
        self.assertEqual(backup.checksum_sha256, original_checksum)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class BackupActionViewTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)
        self.override = override_settings(MEDIA_ROOT=self.temp_media.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.admin = get_user_model().objects.create_superuser(
            username='restore-admin', password='test-pass-123', email='restore@example.com'
        )
        self.normal_user = get_user_model().objects.create_user(
            username='restore-user', password='test-pass-123', email='user@example.com'
        )
        path = os.path.join(self.temp_media.name, 'backups', 'sample.sqlite3')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        connection = sqlite3.connect(path)
        connection.execute('CREATE TABLE sample (id INTEGER PRIMARY KEY)')
        connection.close()
        with open(path, 'rb') as stream:
            checksum = hashlib.sha256(stream.read()).hexdigest()
        self.backup = SystemBackup.objects.create(
            name='可恢复备份', backup_type='full', file_path='backups/sample.sqlite3',
            file_size=os.path.getsize(path), checksum_sha256=checksum,
            status='completed', verification_status='verified', creator=self.admin,
        )

    def test_normal_user_cannot_restore(self):
        self.client.force_login(self.normal_user)
        response = self.client.post(
            reverse('system:restore_backup', args=[self.backup.pk]),
            {'confirmation': self.backup.name},
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_must_enter_exact_backup_name_before_restore(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('system:restore_backup', args=[self.backup.pk]),
            data=json.dumps({'confirmation': '错误名称'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])

    def test_admin_cannot_restore_before_successful_drill(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('system:restore_backup', args=[self.backup.pk]),
            data=json.dumps({'confirmation': self.backup.name}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn('恢复演练', response.json()['message'])

    def test_verify_and_drill_actions_are_available(self):
        self.client.force_login(self.admin)
        verify_response = self.client.post(
            reverse('system:verify_backup', args=[self.backup.pk])
        )
        drill_response = self.client.post(
            reverse('system:drill_backup', args=[self.backup.pk])
        )
        self.assertEqual(verify_response.status_code, 200)
        self.assertTrue(verify_response.json()['success'])
        self.assertEqual(drill_response.status_code, 200)
        self.assertTrue(drill_response.json()['success'])
