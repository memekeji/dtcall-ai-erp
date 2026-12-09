from datetime import date
from unittest.mock import patch

from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models.signals import post_save
from django.test import TestCase

from apps.common.services import DataSyncService, register_signal_handlers
from apps.user.models import Admin, EmployeeFile


class EmployeeProfileSyncTests(TestCase):
    def test_users_without_personal_data_get_distinct_incomplete_files(self):
        first = Admin.objects.create_user(username='profile-first')
        second = Admin.objects.create_user(username='profile-second')
        files = EmployeeFile.objects.filter(employee__in=[first, second])
        self.assertEqual(files.count(), 2)
        for item in files:
            self.assertIsNone(item.birth_date)
            self.assertIsNone(item.id_card)
            self.assertEqual(item.gender, '')
        result = DataSyncService.sync_user_profile()
        self.assertEqual(result, {'created': 0, 'updated': 0, 'unchanged': 2, 'failed': 0})

    def test_sync_maps_real_data_but_preserves_hr_edits(self):
        user = Admin.objects.create_user(username='profile-complete', birthday=19900304,
            idcard='110101199003041234', sex=2, education='本科', native_place='杭州')
        item = EmployeeFile.objects.get(employee=user)
        self.assertEqual(item.birth_date, date(1990, 3, 4))
        self.assertEqual(item.id_card, user.idcard)
        self.assertEqual(item.gender, 'female')
        self.assertEqual(item.education, 'bachelor')
        item.native_place = '人事核实地址'
        item.save()
        user.native_place = '用户新地址'
        user.bank_account = '123456'
        user.save(update_fields=['native_place', 'bank_account'])
        item.refresh_from_db()
        self.assertEqual(item.native_place, '人事核实地址')
        self.assertEqual(item.bank_account, '123456')

    def test_login_only_save_does_not_sync_and_signal_is_not_duplicated(self):
        user = Admin.objects.create_user(username='profile-login')
        register_signal_handlers()
        register_signal_handlers()
        with patch.object(DataSyncService, 'sync_user_profile') as sync:
            user.last_login_ip = '127.0.0.1'
            user.save(update_fields=['last_login_ip', 'last_login_time', 'login_num'])
            sync.assert_not_called()
            user.native_place = '北京'
            user.save(update_fields=['native_place'])
            sync.assert_called_once_with(user.id)

    def test_failure_is_counted_and_does_not_poison_callers_transaction(self):
        user = Admin.objects.create_user(username='profile-error')
        with transaction.atomic(), patch('apps.common.services.EmployeeFile.objects.get_or_create', side_effect=IntegrityError('forced')):
            with self.assertLogs('apps.common.services', level='WARNING'):
                result = DataSyncService.sync_user_profile(user.id)
            self.assertEqual(result['failed'], 1)
            self.assertTrue(Admin.objects.filter(pk=user.pk).exists())

    def test_duplicate_identity_does_not_block_user_creation(self):
        first = Admin.objects.create_user(username='profile-id-one', idcard='110101199003041234')
        second = Admin.objects.create_user(username='profile-id-two', idcard=first.idcard)
        self.assertIsNone(EmployeeFile.objects.get(employee=second).id_card)
        self.assertEqual(EmployeeFile.objects.get(employee=first).id_card, first.idcard)

    def test_demo_marketing_is_not_registered(self):
        self.assertNotIn('apps.ai_orchestrator', {config.name for config in apps.get_app_configs()})
        from apps.user.models.admin_log import AdminLog
        live = post_save._live_receivers(AdminLog)
        for group in live:
            receivers = group if isinstance(group, list) else [group]
            for receiver in receivers:
                self.assertNotIn('ai_orchestrator', getattr(receiver, '__module__', ''))

    def test_legacy_demo_compatibility_app_has_no_login_side_effect(self):
        import importlib
        from apps.ai_orchestrator.apps import AiOrchestratorConfig
        from apps.user.models.admin_log import AdminLog
        config = AiOrchestratorConfig('apps.ai_orchestrator', importlib.import_module('apps.ai_orchestrator'))
        with patch('threading.Thread') as thread:
            config.ready()
            AdminLog.objects.create(admin_id=1, title='用户登录')
        thread.assert_not_called()

    def test_legacy_nine_digit_birthday_timestamp(self):
        from apps.user.utils.date_utils import date_to_timestamp, legacy_date_to_date
        birthday = date(1990, 3, 4)
        self.assertEqual(legacy_date_to_date(date_to_timestamp(birthday)), birthday)
