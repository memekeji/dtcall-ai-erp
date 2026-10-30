from datetime import date, timedelta
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import close_old_connections, connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone

from apps.crm.models import (
    AutomationExecution,
    AutomationRule,
    CRMEvent,
    CRMImmutableError,
    OpportunityStage,
    SalesPipeline,
    SalesTask,
)
from apps.customer.models import Contact, Customer
from apps.department.models import Department
from apps.message.models import Message


User = get_user_model()


class CRMEventContractTests(TestCase):
    def test_publish_event_is_idempotent_and_rejects_key_collision(self):
        from apps.customer.crm.events import EventIdempotencyConflict, publish_event

        first = publish_event(
            event_type='customer.changed',
            aggregate_type='customer.customer',
            aggregate_id='18',
            payload={'field': 'name'},
            idempotency_key='customer:18:name:1',
        )
        second = publish_event(
            event_type='customer.changed',
            aggregate_type='customer.customer',
            aggregate_id='18',
            payload={'field': 'name'},
            idempotency_key='customer:18:name:1',
        )

        self.assertEqual(first.id, second.id)
        self.assertEqual(CRMEvent.objects.count(), 1)
        with self.assertRaises(EventIdempotencyConflict):
            publish_event(
                event_type='customer.changed',
                aggregate_type='customer.customer',
                aggregate_id='18',
                payload={'field': 'industry'},
                idempotency_key='customer:18:name:1',
            )
        with self.assertRaises(ValueError):
            publish_event(
                event_type='customer.changed',
                aggregate_type='customer.customer',
                aggregate_id='18',
                payload=['not', 'an', 'object'],
                idempotency_key='customer:18:invalid-payload',
            )

    def test_replay_creates_a_traceable_new_event_without_mutating_original(self):
        from apps.customer.crm.events import publish_event, replay_event

        original = publish_event(
            event_type='opportunity.changed',
            aggregate_type='crm.opportunity',
            aggregate_id='9',
            payload={'version': 3},
            idempotency_key='opportunity:9:changed:3',
        )
        CRMEvent.objects.filter(pk=original.pk).update(status='completed')

        replay = replay_event(original.id, replay_key='manual-audit-20260727')

        original.refresh_from_db()
        self.assertEqual(original.status, 'completed')
        self.assertEqual(replay.status, 'pending')
        self.assertEqual(replay.payload['_meta']['replay_of'], original.id)
        self.assertEqual(replay.payload['_meta']['automation_depth'], 0)

    def test_stale_processing_event_is_reclaimed_after_worker_timeout(self):
        from apps.customer.crm.events import claim_pending_events, publish_event

        now = timezone.now()
        event = publish_event(
            event_type='customer.changed',
            aggregate_type='customer.customer',
            aggregate_id='18',
            payload={},
            idempotency_key='customer:18:stale-worker',
        )
        CRMEvent.objects.filter(pk=event.pk).update(
            status='processing',
            attempts=1,
            locked_at=now - timedelta(minutes=20),
            locked_by='crashed-worker',
        )

        claimed = claim_pending_events(limit=10, worker_id='replacement', now=now)

        self.assertEqual([item.id for item in claimed], [event.id])
        event.refresh_from_db()
        self.assertEqual(event.attempts, 2)
        self.assertEqual(event.locked_by, 'replacement')

    def test_exhausted_stale_processing_event_is_moved_to_dead(self):
        from apps.customer.crm.events import claim_pending_events, publish_event

        now = timezone.now()
        event = publish_event(
            event_type='customer.changed',
            aggregate_type='customer.customer',
            aggregate_id='18',
            payload={},
            idempotency_key='customer:18:exhausted-worker',
        )
        CRMEvent.objects.filter(pk=event.pk).update(
            status='processing',
            attempts=5,
            locked_at=now - timedelta(minutes=20),
            locked_by='crashed-worker',
        )

        claimed = claim_pending_events(limit=10, worker_id='replacement', now=now)

        self.assertEqual(claimed, [])
        event.refresh_from_db()
        self.assertEqual(event.status, 'dead')
        self.assertIn('租约', event.last_error)


class AutomationConditionContractTests(SimpleTestCase):
    def test_nested_condition_groups_and_whitelisted_comparisons(self):
        from apps.customer.crm.automation import evaluate_conditions

        snapshot = {
            'event': {'event_type': 'opportunity.created'},
            'payload': {'amount': '120000.00', 'labels': ['重点', '年度']},
            'opportunity': {'currency': 'CNY', 'name': '年度采购'},
        }
        conditions = {
            'all': [
                {'field': 'payload.amount', 'operator': 'gte', 'value': '100000'},
                {'field': 'opportunity.currency', 'operator': 'eq', 'value': 'CNY'},
                {
                    'any': [
                        {'field': 'payload.labels', 'operator': 'contains', 'value': '重点'},
                        {'field': 'opportunity.name', 'operator': 'starts_with', 'value': '紧急'},
                    ]
                },
            ]
        }

        self.assertTrue(evaluate_conditions(conditions, snapshot))
        self.assertFalse(evaluate_conditions(
            {'field': 'payload.amount', 'operator': 'lt', 'value': '100000'}, snapshot
        ))

    def test_conditions_reject_unknown_paths_operators_and_executable_values(self):
        from apps.customer.crm.automation import AutomationConfigurationError, evaluate_conditions

        snapshot = {'payload': {'amount': 1}}
        invalid_conditions = (
            {'field': '__class__.__mro__', 'operator': 'eq', 'value': 'x'},
            {'field': 'payload.amount', 'operator': 'eval', 'value': '1'},
            {'field': 'payload.amount', 'operator': 'eq', 'value': {'python': 'import os'}},
        )
        for condition in invalid_conditions:
            with self.subTest(condition=condition):
                with self.assertRaises(AutomationConfigurationError):
                    evaluate_conditions(condition, snapshot)

        too_deep = {'field': 'payload.amount', 'operator': 'eq', 'value': 1}
        for _ in range(12):
            too_deep = {'not': too_deep}
        with self.assertRaises(AutomationConfigurationError):
            evaluate_conditions(too_deep, snapshot)


class AutomationRuleVersionContractTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='automation-author', password='password', did=1)

    def test_published_rule_is_immutable_and_new_version_keeps_logical_code(self):
        from apps.customer.crm.automation import create_rule_version, publish_rule

        draft = AutomationRule.objects.create(
            code='high-value-follow-up',
            name='高价值商机跟进',
            trigger_type='opportunity.created',
            conditions={'field': 'payload.amount', 'operator': 'gte', 'value': 100000},
            actions={'items': [{'type': 'create_task', 'title': '跟进'}]},
            created_by=self.user,
        )
        published = publish_rule(draft.id)
        published.name = '被篡改的规则'
        with self.assertRaises(CRMImmutableError):
            published.save()
        with self.assertRaises(CRMImmutableError):
            AutomationRule.objects.filter(pk=published.id).update(
                conditions={'field': 'payload.amount', 'operator': 'gte', 'value': 1}
            )

        version_two = create_rule_version(published.id, created_by=self.user)

        self.assertEqual(version_two.code, published.code)
        self.assertEqual(version_two.version, 2)
        self.assertEqual(version_two.status, 'draft')
        publish_rule(version_two.id)
        published.refresh_from_db()
        version_two.refresh_from_db()
        self.assertEqual(published.status, 'inactive')
        self.assertEqual(version_two.status, 'active')

    def test_published_rule_cannot_be_reactivated_or_deleted_outside_lifecycle_service(self):
        from apps.customer.crm.automation import publish_rule

        rule = AutomationRule.objects.create(
            code='protected-rule',
            name='受保护规则',
            trigger_type='customer.changed',
            conditions={},
            actions={'items': [{'type': 'notify', 'title': '提醒', 'user_ids': [self.user.id]}]},
            created_by=self.user,
        )
        publish_rule(rule.id)

        with self.assertRaises(CRMImmutableError):
            AutomationRule.objects.filter(pk=rule.id).update(status='inactive')
        with self.assertRaises(CRMImmutableError):
            AutomationRule.objects.filter(pk=rule.id).delete()
        rule.refresh_from_db()
        rule.status = 'draft'
        with self.assertRaises(CRMImmutableError):
            rule.save(update_fields=['status'])
        rule.refresh_from_db()
        with self.assertRaises(CRMImmutableError):
            rule.delete()

    def test_invalid_rule_cannot_be_published(self):
        from apps.customer.crm.automation import AutomationConfigurationError, publish_rule

        rule = AutomationRule.objects.create(
            code='invalid-rule',
            name='无效规则',
            trigger_type='customer.changed',
            conditions={'field': 'payload.amount', 'operator': 'eval', 'value': '1'},
            actions={'items': [{'type': 'run_python', 'code': 'print(1)'}]},
            created_by=self.user,
        )

        with self.assertRaises(AutomationConfigurationError):
            publish_rule(rule.id)
        rule.refresh_from_db()
        self.assertEqual(rule.status, 'draft')

    def test_notification_rule_rejects_external_or_script_action_url(self):
        from apps.customer.crm.automation import AutomationConfigurationError, publish_rule

        unsafe_urls = (
            'javascript:alert(1)',
            '//evil.example/path',
            'https://evil.example',
            '/safe" onload="alert(1)',
        )
        for index, action_url in enumerate(unsafe_urls):
            rule = AutomationRule.objects.create(
                code=f'unsafe-url-{index}',
                name='危险跳转',
                trigger_type='customer.changed',
                conditions={},
                actions={'items': [{
                    'type': 'notify',
                    'title': '提醒',
                    'user_ids': [self.user.id],
                    'action_url': action_url,
                }]},
                created_by=self.user,
            )
            with self.subTest(action_url=action_url):
                with self.assertRaises(AutomationConfigurationError):
                    publish_rule(rule.id)


class RecordingNotificationAdapter:
    def __init__(self, *, failures=0):
        self.failures = failures
        self.calls = []

    def send(self, **message):
        self.calls.append(message)
        if len(self.calls) <= self.failures:
            raise RuntimeError('notification transport unavailable')
        return {'notification_id': len(self.calls)}


class CRMAutomationExecutionContractTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='automation-owner', password='password', did=1)
        self.assignee = User.objects.create_user(username='automation-assignee', password='password', did=1)
        self.department = Department.objects.create(name='自动化销售部')
        self.customer = Customer.objects.create(name='自动化示例客户', belong_uid=self.owner.id)
        self.contact = Contact.objects.create(
            customer=self.customer,
            contact_person='采购负责人',
            phone='13800138111',
            email='automation@example.com',
            is_primary=True,
        )
        self.pipeline = SalesPipeline.objects.create(code='automation-pipeline', name='自动化流程')
        self.stage = OpportunityStage.objects.create(
            pipeline=self.pipeline,
            code='discovery',
            name='需求发现',
            sort_order=1,
            probability=Decimal('10.00'),
        )

    def create_opportunity(self):
        from apps.customer.crm.services import create_opportunity

        return create_opportunity(
            customer=self.customer,
            primary_contact=self.contact,
            pipeline=self.pipeline,
            stage=self.stage,
            owner=self.owner,
            department=self.department,
            name='自动化年度采购',
            amount=Decimal('120000.00'),
            expected_close_date=date.today() + timedelta(days=30),
            actor=self.owner,
        )

    def create_rule(self, *, trigger='opportunity.created', conditions=None, actions=None, code='rule'):
        return AutomationRule.objects.create(
            code=code,
            name=code,
            trigger_type=trigger,
            status='active',
            conditions=conditions or {},
            actions={'items': actions or []},
            created_by=self.owner,
        )

    def test_executes_task_field_assignment_and_notification_actions_once(self):
        from apps.customer.crm.automation import process_pending_events

        opportunity = self.create_opportunity()
        self.create_rule(
            code='enterprise-fast-response',
            conditions={'field': 'opportunity.amount', 'operator': 'gte', 'value': '100000'},
            actions=[
                {
                    'type': 'create_task',
                    'title': '24小时内完成高价值商机跟进',
                    'owner_id': self.assignee.id,
                    'due_in_minutes': 1440,
                    'priority': 'urgent',
                },
                {'type': 'update_field', 'field': 'risk_summary', 'value': '高价值商机需优先跟进'},
                {'type': 'assign', 'owner_id': self.assignee.id},
                {
                    'type': 'notify',
                    'title': '高价值商机提醒',
                    'content': '请及时处理',
                    'user_ids': [self.assignee.id],
                },
            ],
        )
        adapter = RecordingNotificationAdapter()

        first = process_pending_events(limit=10, worker_id='test-worker', notification_adapter=adapter)
        second = process_pending_events(limit=10, worker_id='test-worker', notification_adapter=adapter)
        third = process_pending_events(limit=10, worker_id='test-worker', notification_adapter=adapter)

        opportunity.refresh_from_db()
        task = SalesTask.objects.get(opportunity=opportunity)
        self.assertEqual(first.completed, 1)
        self.assertEqual(second.completed, 1)
        self.assertEqual(third.completed, 0)
        self.assertEqual(task.owner, self.assignee)
        self.assertEqual(task.priority, 'urgent')
        self.assertEqual(opportunity.risk_summary, '高价值商机需优先跟进')
        self.assertEqual(opportunity.owner, self.assignee)
        self.assertEqual(len(adapter.calls), 1)
        self.assertTrue(adapter.calls[0]['idempotency_key'])
        self.assertEqual(AutomationExecution.objects.count(), 2)

    def test_delayed_action_is_scheduled_then_executed_when_due(self):
        from apps.customer.crm.automation import process_pending_events

        opportunity = self.create_opportunity()
        now = timezone.now()
        self.create_rule(
            code='delayed-follow-up',
            actions=[{
                'type': 'create_task',
                'title': '三天后复盘',
                'owner_id': self.owner.id,
                'delay_seconds': 3600,
            }],
        )

        process_pending_events(limit=10, worker_id='test-worker', now=now)
        delayed = CRMEvent.objects.get(event_type='automation.action_due')
        self.assertGreaterEqual(delayed.available_at, now + timedelta(seconds=3600))
        self.assertFalse(SalesTask.objects.filter(title='三天后复盘').exists())

        process_pending_events(
            limit=10,
            worker_id='test-worker',
            now=now + timedelta(seconds=3601),
        )
        self.assertTrue(SalesTask.objects.filter(
            title='三天后复盘', opportunity=opportunity
        ).exists())

    def test_transient_failure_retries_without_duplicate_side_effects(self):
        from apps.customer.crm.automation import process_pending_events

        opportunity = self.create_opportunity()
        now = timezone.now()
        source_event = CRMEvent.objects.get(
            event_type='opportunity.created', aggregate_id=str(opportunity.id)
        )
        self.create_rule(
            code='retry-notification',
            actions=[{
                'type': 'notify',
                'title': '重试提醒',
                'content': '测试',
                'user_ids': [self.owner.id],
            }],
        )
        adapter = RecordingNotificationAdapter(failures=1)

        scheduled = process_pending_events(
            limit=10, worker_id='test-worker', notification_adapter=adapter, now=now
        )
        failed = process_pending_events(
            limit=10, worker_id='test-worker', notification_adapter=adapter, now=now
        )
        event = CRMEvent.objects.get(event_type='automation.action_due')
        source_event.refresh_from_db()
        event.refresh_from_db()
        self.assertEqual(scheduled.completed, 1)
        self.assertEqual(source_event.status, 'completed')
        self.assertEqual(failed.failed, 1)
        self.assertEqual(event.status, 'failed')
        self.assertGreater(event.available_at, now)

        succeeded = process_pending_events(
            limit=10,
            worker_id='test-worker',
            retry_failed=True,
            notification_adapter=adapter,
            now=now + timedelta(seconds=3),
        )
        event.refresh_from_db()
        execution = AutomationExecution.objects.get(event=event)
        self.assertEqual(succeeded.completed, 1)
        self.assertEqual(event.status, 'completed')
        self.assertEqual(execution.attempts, 2)
        self.assertEqual(len(adapter.calls), 2)
        self.assertEqual(
            adapter.calls[0]['idempotency_key'],
            adapter.calls[1]['idempotency_key'],
        )

    def test_failure_execution_is_recorded_against_the_rule_that_failed(self):
        from apps.customer.crm.automation import process_pending_events

        opportunity = self.create_opportunity()
        event = CRMEvent.objects.get(aggregate_id=str(opportunity.id))
        healthy = self.create_rule(
            code='a-healthy-rule',
            actions=[{'type': 'create_task', 'title': '事务内任务', 'owner_id': self.owner.id}],
        )
        failing = self.create_rule(
            code='z-failing-rule',
            actions=[{
                'type': 'notify',
                'title': '失败通知',
                'user_ids': [self.owner.id],
            }],
        )

        first = process_pending_events(
            limit=10,
            worker_id='test-worker',
            notification_adapter=RecordingNotificationAdapter(failures=1),
        )
        adapter = RecordingNotificationAdapter(failures=1)
        second = process_pending_events(
            limit=10,
            worker_id='test-worker',
            notification_adapter=adapter,
        )

        event.refresh_from_db()
        notification_event = CRMEvent.objects.get(event_type='automation.action_due')
        healthy_execution = AutomationExecution.objects.get(rule=healthy, event=event)
        failing_execution = AutomationExecution.objects.get(rule=failing, event=event)
        delivery_execution = AutomationExecution.objects.get(
            rule=failing, event=notification_event
        )
        self.assertEqual(first.completed, 1)
        self.assertEqual(second.failed, 1)
        self.assertEqual(healthy_execution.status, 'completed')
        self.assertEqual(failing_execution.status, 'completed')
        self.assertEqual(delivery_execution.status, 'failed')
        self.assertTrue(SalesTask.objects.filter(title='事务内任务').exists())

    def test_default_notification_adapter_persists_json_safe_result(self):
        from apps.customer.crm.automation import process_pending_events

        opportunity = self.create_opportunity()
        self.create_rule(
            code='default-notification',
            actions=[{
                'type': 'notify',
                'title': '默认通知',
                'content': '可序列化结果',
                'user_ids': [self.owner.id],
                'action_url': f'/customer/{self.customer.id}/',
            }],
        )

        process_pending_events(limit=10, worker_id='test-worker')
        result = process_pending_events(limit=10, worker_id='test-worker')

        delivery_event = CRMEvent.objects.get(event_type='automation.action_due')
        execution = AutomationExecution.objects.get(event=delivery_event)
        self.assertEqual(result.completed, 1)
        self.assertEqual(Message.objects.get(title='默认通知').action_url, f'/customer/{self.customer.id}/')
        self.assertIsInstance(execution.result['actions'][0]['message_id'], int)

    def test_invalid_action_is_a_permanent_failure(self):
        from apps.customer.crm.automation import process_pending_events

        opportunity = self.create_opportunity()
        event = CRMEvent.objects.get(aggregate_id=str(opportunity.id))
        self.create_rule(code='unsafe-action', actions=[{'type': 'run_python', 'code': 'open("x")'}])

        result = process_pending_events(limit=10, worker_id='test-worker')

        event.refresh_from_db()
        execution = AutomationExecution.objects.get(event=event)
        self.assertEqual(result.dead, 1)
        self.assertEqual(event.status, 'dead')
        self.assertEqual(execution.status, 'failed')
        self.assertIn('不支持', execution.error)

    def test_dry_run_evaluates_without_claiming_or_writing(self):
        from apps.customer.crm.automation import process_pending_events

        opportunity = self.create_opportunity()
        event = CRMEvent.objects.get(aggregate_id=str(opportunity.id))
        self.create_rule(
            code='dry-run-rule',
            actions=[{'type': 'create_task', 'title': '不应创建', 'owner_id': self.owner.id}],
        )

        result = process_pending_events(limit=10, worker_id='test-worker', dry_run=True)

        event.refresh_from_db()
        self.assertEqual(result.previewed, 1)
        self.assertEqual(event.status, 'pending')
        self.assertFalse(AutomationExecution.objects.exists())
        self.assertFalse(SalesTask.objects.filter(title='不应创建').exists())

    def test_emitted_events_stop_at_the_configured_loop_depth(self):
        from apps.customer.crm.automation import MAX_AUTOMATION_DEPTH, process_pending_events
        from apps.customer.crm.events import publish_event

        publish_event(
            event_type='automation.loop-test',
            aggregate_type='customer.customer',
            aggregate_id=str(self.customer.id),
            payload={},
            idempotency_key='loop-test:root',
        )
        self.create_rule(
            trigger='automation.loop-test',
            code='loop-guard',
            actions=[{'type': 'emit_event', 'event_type': 'automation.loop-test'}],
        )

        for _ in range(MAX_AUTOMATION_DEPTH + 3):
            process_pending_events(limit=20, worker_id='test-worker')

        events = CRMEvent.objects.filter(event_type='automation.loop-test')
        self.assertEqual(events.count(), MAX_AUTOMATION_DEPTH + 1)
        self.assertFalse(events.filter(status__in=['pending', 'failed', 'processing']).exists())

    def test_management_command_forwards_processing_flags(self):
        with patch('apps.customer.management.commands.process_crm_events.process_pending_events') as process:
            process.return_value.as_dict.return_value = {'completed': 0}

            call_command(
                'process_crm_events',
                '--once',
                '--limit', '7',
                '--retry-failed',
                '--dry-run',
                verbosity=0,
            )

        process.assert_called_once()
        kwargs = process.call_args.kwargs
        self.assertEqual(kwargs['limit'], 7)
        self.assertTrue(kwargs['retry_failed'])
        self.assertTrue(kwargs['dry_run'])

    def test_management_command_scans_finance_due_reminders_with_order_reminders(self):
        with (
            patch('apps.customer.management.commands.process_crm_events.process_pending_events') as process,
            patch('apps.customer.management.commands.process_crm_events.process_order_expiry_reminders') as order_reminders,
            patch('apps.customer.management.commands.process_crm_events.process_finance_due_reminders') as finance_reminders,
        ):
            process.return_value.as_dict.return_value = {'completed': 0}
            order_reminders.return_value = {'notified': 0}
            finance_reminders.return_value = {'notified': 0}
            call_command('process_crm_events', '--once', '--limit', '9', verbosity=0)

        order_reminders.assert_called_once_with(limit=9)
        finance_reminders.assert_called_once_with(limit=9)


@skipUnless(connection.vendor == 'postgresql', '需要PostgreSQL行锁语义')
class CRMAutomationPostgreSQLConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.user = User.objects.create_user(
            username='automation-concurrency', password='password', did=1
        )

    def test_two_workers_claim_one_event_exactly_once(self):
        from apps.customer.crm.events import claim_pending_events, publish_event

        publish_event(
            event_type='customer.changed',
            aggregate_type='customer.customer',
            aggregate_id='1',
            payload={},
            idempotency_key='concurrent-claim:event:1',
        )
        barrier = Barrier(2)

        def claim(worker_id):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return len(claim_pending_events(limit=1, worker_id=worker_id))
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(claim, ('worker-a', 'worker-b')))

        self.assertCountEqual(outcomes, [0, 1])
        event = CRMEvent.objects.get(idempotency_key='concurrent-claim:event:1')
        self.assertEqual(event.status, 'processing')
        self.assertEqual(event.attempts, 1)

    def test_new_versions_serialize_across_different_historical_sources(self):
        from apps.customer.crm.automation import create_rule_version, publish_rule

        version_one = AutomationRule.objects.create(
            code='concurrent-version',
            name='并发版本规则',
            trigger_type='customer.changed',
            conditions={},
            actions={'items': [{'type': 'create_task', 'title': '并发版本任务'}]},
            created_by=self.user,
        )
        publish_rule(version_one.id)
        version_two = create_rule_version(version_one.id, created_by=self.user)
        publish_rule(version_two.id)
        barrier = Barrier(2)

        def create_from(source_id):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return create_rule_version(source_id, created_by=self.user).version
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            versions = list(pool.map(create_from, (version_one.id, version_two.id)))

        self.assertCountEqual(versions, [3, 4])
        self.assertEqual(
            list(AutomationRule.objects.filter(code='concurrent-version').order_by(
                'version'
            ).values_list('version', flat=True)),
            [1, 2, 3, 4],
        )
