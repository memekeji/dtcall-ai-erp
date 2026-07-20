import hashlib
from datetime import datetime, timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from apps.spider.connectors.base import (
    ComplianceDeclaration,
    Connector,
    ConnectorCapabilities,
    ConnectorDisabled,
    ConnectorHealth,
    DiscoveredCandidate,
    FetchedDocument,
    FieldCandidate,
    RetryableSourceError,
    SourceAccessRestricted,
    SourceRateLimited,
)
from apps.spider.connectors.icp_public import IcpPublicConnector
from apps.spider.connectors.recruitment_public import (
    RecruitmentPublicConnector,
)
from apps.spider.connectors.registry import ConnectorRegistry
from apps.spider.connectors.registry_public import RegistryPublicConnector
from apps.spider.connectors.tender_public import TenderPublicConnector
from apps.spider.connectors.website import WebsiteConnector
from apps.spider.models import (
    AcquisitionRun,
    AcquisitionStep,
    AcquisitionTask,
    SourceDocument,
)
from apps.spider.services.leases import (
    LeaseOwnershipError,
    claim_next_run,
    heartbeat,
    release_lease,
)
from apps.spider.services.orchestrator import (
    DEFAULT_SOURCE_KEYS,
    AcquisitionOrchestrator,
    AcquisitionWorker,
    build_default_registry,
)


NOW = datetime(2026, 7, 20, 8, 0)


class MutableClock:
    def __init__(self, current=NOW):
        self.current = current

    def __call__(self):
        return self.current

    def advance(self, **kwargs):
        self.current += timedelta(**kwargs)


class LocalConnector(Connector):
    enabled = True
    compliance = ComplianceDeclaration(allows_automated_access=True)

    def __init__(
        self,
        key="local",
        *,
        candidates=1,
        next_cursor=None,
        discover_error=None,
        fetch_callback=None,
        linked_candidates=(),
    ):
        self.key = key
        self.candidate_count = candidates
        self.next_cursor = next_cursor
        self.discover_error = discover_error
        self.fetch_callback = fetch_callback
        self.linked_candidates = tuple(linked_candidates)
        self.discover_cursors = []
        self.fetched_urls = []

    def _candidate(self, number):
        return DiscoveredCandidate(
            source_key=self.key,
            source_url=f"https://local.test/company/{number}",
            source_record_key=f"company-{number}",
            observed_at=NOW,
        )

    def discover(self, spec, cursor=None):
        self.discover_cursors.append(cursor)
        if self.discover_error is not None:
            raise self.discover_error
        candidates = tuple(
            self._candidate(number) for number in range(self.candidate_count)
        )
        return candidates, self.next_cursor

    def fetch(self, candidate):
        self.fetched_urls.append(candidate.source_url)
        if self.fetch_callback is not None:
            self.fetch_callback(candidate)
        content = candidate.source_record_key.encode("utf-8")
        return FetchedDocument(
            source_key=self.key,
            source_url=candidate.source_url,
            observed_at=NOW,
            content=content,
            content_type="text/html",
            content_hash=hashlib.sha256(content).hexdigest(),
        )

    def extract(self, document):
        number = document.source_url.rsplit("/", 1)[-1]
        return (
            FieldCandidate(
                source_key=self.key,
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="enterprise_name",
                value=f"本地测试企业{number}",
                confidence=0.99,
            ),
        )

    def discover_from_document(self, document):
        return self.linked_candidates

    def health_check(self):
        return ConnectorHealth(available=True)

    def capabilities(self):
        return ConnectorCapabilities(fields=("enterprise_name",))


class DisabledConnector(LocalConnector):
    enabled = False


class AcquisitionTestMixin:
    def create_task(
        self,
        *,
        sources=("local",),
        status=AcquisitionTask.Status.QUEUED,
    ):
        return AcquisitionTask.objects.create(
            name="可恢复采集测试",
            target_description="采集公开企业资料",
            target_count=10,
            target_spec={"regions": ["上海"]},
            source_config={"sources": list(sources)},
            status=status,
            next_run_at=NOW,
        )

    def create_run(self, *, task=None, **overrides):
        values = {
            "task": task or self.create_task(),
            "status": AcquisitionRun.Status.PENDING,
        }
        values.update(overrides)
        return AcquisitionRun.objects.create(**values)

    def claim(self, run, worker_id="worker-1", *, clock=None):
        claimed = claim_next_run(
            worker_id,
            now=(clock or MutableClock())(),
            lease_duration=timedelta(seconds=60),
        )
        self.assertIsNotNone(claimed)
        self.assertEqual(claimed.pk, run.pk)
        return claimed

    def orchestrator(self, connectors, clock=None, **kwargs):
        return AcquisitionOrchestrator(
            registry=ConnectorRegistry(connectors),
            clock=clock or MutableClock(),
            **kwargs,
        )


class LeaseTests(AcquisitionTestMixin, TestCase):
    def test_claim_materializes_a_run_for_a_due_queued_task(self):
        task = self.create_task()

        claimed = claim_next_run(
            "worker-1",
            now=NOW,
            lease_duration=timedelta(seconds=30),
        )

        self.assertIsNotNone(claimed)
        self.assertEqual(claimed.task_id, task.pk)
        self.assertEqual(task.runs.count(), 1)
        task.refresh_from_db()
        self.assertEqual(task.status, AcquisitionTask.Status.PLANNING)

    def test_claim_is_atomic_and_excludes_duplicate_worker(self):
        run = self.create_run()

        claimed = claim_next_run(
            "worker-1",
            now=NOW,
            lease_duration=timedelta(seconds=30),
        )
        duplicate = claim_next_run(
            "worker-2",
            now=NOW,
            lease_duration=timedelta(seconds=30),
        )

        self.assertEqual(claimed.pk, run.pk)
        self.assertIsNone(duplicate)
        run.refresh_from_db()
        self.assertEqual(run.status, AcquisitionRun.Status.RUNNING)
        self.assertEqual(run.lease_owner, "worker-1")
        self.assertEqual(run.heartbeat_at, NOW)
        self.assertEqual(run.lease_expires_at, NOW + timedelta(seconds=30))

    def test_expired_lease_is_recovered_and_attempt_is_incremented(self):
        run = self.create_run(
            status=AcquisitionRun.Status.RUNNING,
            lease_owner="dead-worker",
            heartbeat_at=NOW - timedelta(minutes=2),
            lease_expires_at=NOW - timedelta(seconds=1),
            attempt=2,
        )

        claimed = claim_next_run(
            "replacement-worker",
            now=NOW,
            lease_duration=timedelta(seconds=45),
        )

        self.assertEqual(claimed.pk, run.pk)
        self.assertEqual(claimed.lease_owner, "replacement-worker")
        self.assertEqual(claimed.attempt, 3)

    def test_heartbeat_renews_only_the_owner_lease(self):
        run = self.claim(self.create_run())

        renewed = heartbeat(
            run.pk,
            "worker-1",
            now=NOW + timedelta(seconds=20),
            lease_duration=timedelta(seconds=60),
        )

        self.assertEqual(renewed.heartbeat_at, NOW + timedelta(seconds=20))
        self.assertEqual(
            renewed.lease_expires_at,
            NOW + timedelta(seconds=80),
        )
        with self.assertRaises(LeaseOwnershipError):
            heartbeat(run.pk, "worker-2", now=NOW)
        with self.assertRaises(LeaseOwnershipError):
            release_lease(run.pk, "worker-2", now=NOW)


class OrchestratorTests(AcquisitionTestMixin, TestCase):
    def test_default_registry_explicitly_contains_all_default_sources(self):
        expected = {
            "registry-public": RegistryPublicConnector,
            "icp-public": IcpPublicConnector,
            "tender-public": TenderPublicConnector,
            "recruitment-public": RecruitmentPublicConnector,
            "website": WebsiteConnector,
        }

        with patch("httpx.Client.send") as send:
            registry = build_default_registry()
            connectors = {
                key: registry.get(key) for key in DEFAULT_SOURCE_KEYS
            }

        self.assertEqual(set(DEFAULT_SOURCE_KEYS), set(expected))
        self.assertEqual(set(connectors), set(expected))
        for key, connector_type in expected.items():
            self.assertIsInstance(connectors[key], connector_type)
        send.assert_not_called()

    def test_bounded_batch_persists_cursor_and_document_step(self):
        connector = LocalConnector(candidates=5, next_cursor={"page": 2})
        run = self.create_run()
        self.claim(run)

        self.orchestrator([connector], batch_size=2).process_run(
            run.pk,
            "worker-1",
        )

        step = AcquisitionStep.objects.get(run=run, source_key="local")
        self.assertEqual(len(connector.fetched_urls), 2)
        self.assertEqual(step.cursor, {"page": 2})
        self.assertEqual(step.status, AcquisitionStep.Status.PENDING)
        self.assertEqual(step.stats["processed"], 2)
        self.assertEqual(SourceDocument.objects.filter(step=step).count(), 2)

    def test_candidates_over_batch_limit_are_resumed_without_loss(self):
        clock = MutableClock()
        connector = LocalConnector(candidates=3)
        run = self.create_run()
        orchestrator = self.orchestrator([connector], clock, batch_size=2)
        self.claim(run, clock=clock)

        orchestrator.process_run(run.pk, "worker-1")

        step = AcquisitionStep.objects.get(run=run, source_key="local")
        self.assertEqual(step.status, AcquisitionStep.Status.PENDING)
        self.assertEqual(len(step.stats["pending_candidates"]), 1)

        self.claim(run, clock=clock)
        orchestrator.process_run(run.pk, "worker-1")

        step.refresh_from_db()
        self.assertEqual(step.status, AcquisitionStep.Status.COMPLETED)
        self.assertEqual(len(connector.fetched_urls), 3)
        self.assertEqual(len(connector.discover_cursors), 1)

    def test_resume_passes_persisted_cursor_to_connector(self):
        connector = LocalConnector(candidates=0)
        run = self.create_run(status=AcquisitionRun.Status.RUNNING)
        AcquisitionStep.objects.create(
            run=run,
            source_key="local",
            cursor={"page": 7},
        )
        self.claim(run)

        self.orchestrator([connector]).process_run(run.pk, "worker-1")

        self.assertEqual(connector.discover_cursors, [{"page": 7}])

    def _assert_expired_run_resumes_from_task_status(self, task_status):
        task = self.create_task(status=task_status)
        run = self.create_run(
            task=task,
            status=AcquisitionRun.Status.RUNNING,
            lease_owner="expired-worker",
            heartbeat_at=NOW - timedelta(minutes=2),
            lease_expires_at=NOW - timedelta(seconds=1),
        )
        AcquisitionStep.objects.create(
            run=run,
            source_key="local",
            status=AcquisitionStep.Status.COMPLETED,
            stats={"processed": 1},
            finished_at=NOW - timedelta(minutes=1),
        )
        self.claim(run, "replacement-worker")

        self.orchestrator([LocalConnector()]).process_run(
            run.pk,
            "replacement-worker",
        )

        run.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(run.status, AcquisitionRun.Status.COMPLETED)
        self.assertEqual(task.status, AcquisitionTask.Status.COMPLETED)
        self.assertIn("qualification", run.stats)

    def test_expired_run_resumes_from_enriching(self):
        self._assert_expired_run_resumes_from_task_status(
            AcquisitionTask.Status.ENRICHING,
        )

    def test_expired_run_resumes_from_qualifying(self):
        self._assert_expired_run_resumes_from_task_status(
            AcquisitionTask.Status.QUALIFYING,
        )

    def _assert_fetch_retry_preserves_queue(self, error):
        clock = MutableClock()
        failures = [error]

        def fail_once(_candidate):
            if failures:
                raise failures.pop()

        connector = LocalConnector(
            candidates=3,
            next_cursor={"page": 2},
            fetch_callback=fail_once,
        )
        run = self.create_run()
        orchestrator = self.orchestrator(
            [connector],
            clock,
            batch_size=3,
            retry_base_seconds=1,
        )
        self.claim(run, clock=clock)

        orchestrator.process_run(run.pk, "worker-1")

        step = AcquisitionStep.objects.get(run=run, source_key="local")
        pending_keys = [
            value["source_record_key"]
            for value in step.stats["pending_candidates"]
        ]
        self.assertEqual(
            pending_keys,
            ["company-0", "company-1", "company-2"],
        )
        self.assertEqual(step.stats["pending_next_cursor"], {"page": 2})

        clock.current = step.next_run_at
        self.claim(run, clock=clock)
        orchestrator.process_run(run.pk, "worker-1")

        step.refresh_from_db()
        self.assertEqual(
            connector.fetched_urls,
            [
                "https://local.test/company/0",
                "https://local.test/company/0",
                "https://local.test/company/1",
                "https://local.test/company/2",
            ],
        )
        self.assertEqual(step.cursor, {"page": 2})
        self.assertNotIn("pending_candidates", step.stats)
        self.assertNotIn("pending_next_cursor", step.stats)

    def test_fetch_rate_limit_preserves_queue_and_next_cursor(self):
        self._assert_fetch_retry_preserves_queue(
            SourceRateLimited("slow down", retry_after="1"),
        )

    def test_fetch_retryable_error_preserves_queue_and_next_cursor(self):
        self._assert_fetch_retry_preserves_queue(
            RetryableSourceError("temporary outage"),
        )

    def test_retryable_error_uses_exponential_backoff(self):
        connector = LocalConnector(
            discover_error=RetryableSourceError("temporary outage"),
        )
        run = self.create_run()
        self.claim(run)

        self.orchestrator([connector], retry_base_seconds=30).process_run(
            run.pk,
            "worker-1",
        )

        step = AcquisitionStep.objects.get(run=run, source_key="local")
        self.assertEqual(step.status, AcquisitionStep.Status.PENDING)
        self.assertEqual(step.attempt, 1)
        self.assertEqual(step.next_run_at, NOW + timedelta(seconds=30))
        self.assertIn("temporary outage", step.error)

    def test_rate_limit_honors_retry_after(self):
        connector = LocalConnector(
            discover_error=SourceRateLimited("slow down", retry_after="120"),
        )
        run = self.create_run()
        self.claim(run)

        self.orchestrator([connector], retry_base_seconds=30).process_run(
            run.pk,
            "worker-1",
        )

        step = AcquisitionStep.objects.get(run=run, source_key="local")
        self.assertEqual(step.next_run_at, NOW + timedelta(seconds=120))
        self.assertEqual(step.stats["rate_limited"], 1)

    def test_repeated_retryable_errors_open_persisted_circuit(self):
        clock = MutableClock()
        connector = LocalConnector(
            discover_error=RetryableSourceError("upstream unavailable"),
        )
        run = self.create_run()
        orchestrator = self.orchestrator(
            [connector],
            clock,
            retry_base_seconds=1,
            circuit_threshold=3,
            circuit_cooldown_seconds=90,
        )

        for _attempt in range(3):
            self.claim(run, clock=clock)
            orchestrator.process_run(run.pk, "worker-1")
            step = AcquisitionStep.objects.get(run=run, source_key="local")
            if step.next_run_at:
                clock.current = step.next_run_at

        step.refresh_from_db()
        self.assertEqual(step.stats["circuit"]["state"], "open")
        self.assertEqual(step.stats["circuit"]["failures"], 3)
        self.assertEqual(
            step.next_run_at,
            clock.current,
        )

    def test_successful_batches_do_not_consume_retry_budget(self):
        clock = MutableClock()

        def fail_last(candidate):
            if candidate.source_record_key == "company-2":
                raise RetryableSourceError("last candidate unavailable")

        connector = LocalConnector(
            candidates=3,
            fetch_callback=fail_last,
        )
        run = self.create_run()
        orchestrator = self.orchestrator(
            [connector],
            clock,
            batch_size=1,
            max_retries=2,
            retry_base_seconds=1,
        )

        for _batch in range(3):
            self.claim(run, clock=clock)
            orchestrator.process_run(run.pk, "worker-1")
            step = AcquisitionStep.objects.get(run=run, source_key="local")
            if step.next_run_at:
                clock.current = step.next_run_at

        self.assertEqual(step.attempt, 3)
        self.assertEqual(step.stats["retry_attempts"], 1)
        self.assertEqual(step.status, AcquisitionStep.Status.PENDING)

        self.claim(run, clock=clock)
        orchestrator.process_run(run.pk, "worker-1")

        step.refresh_from_db()
        self.assertEqual(step.stats["retry_attempts"], 2)
        self.assertEqual(step.status, AcquisitionStep.Status.FAILED)

    def test_successful_retry_resets_retry_attempts(self):
        clock = MutableClock()
        failures = [RetryableSourceError("temporary outage")]

        def fail_once(_candidate):
            if failures:
                raise failures.pop()

        connector = LocalConnector(candidates=1, fetch_callback=fail_once)
        run = self.create_run()
        orchestrator = self.orchestrator(
            [connector],
            clock,
            retry_base_seconds=1,
        )
        self.claim(run, clock=clock)
        orchestrator.process_run(run.pk, "worker-1")

        step = AcquisitionStep.objects.get(run=run, source_key="local")
        self.assertEqual(step.stats["retry_attempts"], 1)

        clock.current = step.next_run_at
        self.claim(run, clock=clock)
        orchestrator.process_run(run.pk, "worker-1")

        step.refresh_from_db()
        self.assertEqual(step.status, AcquisitionStep.Status.COMPLETED)
        self.assertEqual(step.stats["retry_attempts"], 0)

    def test_disabled_list_mapping_does_not_create_step(self):
        task = self.create_task()
        task.source_config = {
            "sources": [
                {"key": "disabled", "enabled": False},
                {"key": "local", "enabled": True},
            ],
        }
        task.save(update_fields={"source_config", "updated_at"})
        run = self.create_run(task=task)
        self.claim(run)

        self.orchestrator([LocalConnector()]).process_run(run.pk, "worker-1")

        self.assertEqual(
            list(run.steps.values_list("source_key", flat=True)),
            ["local"],
        )

    def test_zero_enabled_sources_fail_without_immediate_reschedule(self):
        task = self.create_task(sources=())
        run = self.create_run(task=task)
        self.claim(run)

        self.orchestrator([LocalConnector()]).process_run(run.pk, "worker-1")

        run.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(run.status, AcquisitionRun.Status.FAILED)
        self.assertEqual(task.status, AcquisitionTask.Status.FAILED)
        self.assertTrue(run.error)
        self.assertIsNone(task.next_run_at)

    def test_cancel_request_stops_at_candidate_boundary(self):
        run = self.create_run()

        def request_cancel(_candidate):
            AcquisitionRun.objects.filter(pk=run.pk).update(
                cancel_requested_at=NOW,
            )

        connector = LocalConnector(candidates=3, fetch_callback=request_cancel)
        self.claim(run)

        self.orchestrator([connector], batch_size=3).process_run(
            run.pk,
            "worker-1",
        )

        run.refresh_from_db()
        run.task.refresh_from_db()
        self.assertEqual(len(connector.fetched_urls), 1)
        self.assertEqual(run.status, AcquisitionRun.Status.CANCELLED)
        self.assertEqual(run.task.status, AcquisitionTask.Status.CANCELLED)

    def test_discover_from_document_is_processed_within_batch_bound(self):
        linked = DiscoveredCandidate(
            source_key="local",
            source_url="https://local.test/company/linked",
            source_record_key="company-linked",
            observed_at=NOW,
        )
        connector = LocalConnector(candidates=1, linked_candidates=(linked,))
        run = self.create_run()
        self.claim(run)

        self.orchestrator([connector], batch_size=2).process_run(
            run.pk,
            "worker-1",
        )

        self.assertEqual(
            connector.fetched_urls,
            [
                "https://local.test/company/0",
                "https://local.test/company/linked",
            ],
        )

    @patch("apps.spider.services.orchestrator.import_qualified_profile")
    @patch("apps.spider.services.orchestrator.evaluate_qualification")
    def test_success_qualifies_profiles_and_completes_run_and_task(
        self,
        evaluate,
        import_profile,
    ):
        evaluate.return_value = SimpleNamespace(qualified=True)
        connector = LocalConnector(candidates=1)
        run = self.create_run()
        self.claim(run)

        self.orchestrator([connector]).process_run(run.pk, "worker-1")

        run.refresh_from_db()
        run.task.refresh_from_db()
        self.assertEqual(run.status, AcquisitionRun.Status.COMPLETED)
        self.assertEqual(run.task.status, AcquisitionTask.Status.COMPLETED)
        self.assertEqual(run.stats["qualification"]["evaluated"], 1)
        self.assertEqual(run.stats["qualification"]["qualified"], 1)
        self.assertEqual(run.stats["qualification"]["imported"], 1)
        self.assertEqual(evaluate.call_count, 1)
        self.assertEqual(import_profile.call_count, 1)

    def test_disabled_source_is_failed_instead_of_fake_success(self):
        good = LocalConnector("good", candidates=1)
        disabled = DisabledConnector("disabled", candidates=1)
        run = self.create_run(
            task=self.create_task(sources=("good", "disabled")),
        )
        self.claim(run)

        self.orchestrator([good, disabled]).process_run(run.pk, "worker-1")

        run.refresh_from_db()
        run.task.refresh_from_db()
        disabled_step = AcquisitionStep.objects.get(
            run=run,
            source_key="disabled",
        )
        self.assertEqual(disabled_step.status, AcquisitionStep.Status.FAILED)
        self.assertEqual(run.status, AcquisitionRun.Status.PARTIAL)
        self.assertEqual(run.task.status, AcquisitionTask.Status.PARTIAL)

    def test_all_restricted_sources_fail_run_and_task(self):
        restricted = LocalConnector(
            discover_error=SourceAccessRestricted("login required"),
        )
        run = self.create_run()
        self.claim(run)

        self.orchestrator([restricted]).process_run(run.pk, "worker-1")

        run.refresh_from_db()
        run.task.refresh_from_db()
        self.assertEqual(run.status, AcquisitionRun.Status.FAILED)
        self.assertEqual(run.task.status, AcquisitionTask.Status.FAILED)

    def test_non_owner_cannot_process_claimed_run(self):
        connector = LocalConnector()
        run = self.create_run()
        self.claim(run, "worker-1")

        with self.assertRaises(LeaseOwnershipError):
            self.orchestrator([connector]).process_run(run.pk, "worker-2")

        self.assertEqual(connector.fetched_urls, [])

    def test_lease_is_released_in_finally_after_unexpected_error(self):
        run = self.create_run()
        self.claim(run)
        orchestrator = self.orchestrator([LocalConnector()])

        with patch.object(
            orchestrator,
            "_process_claimed_run",
            side_effect=RuntimeError("worker crash"),
        ):
            with self.assertRaisesRegex(RuntimeError, "worker crash"):
                orchestrator.process_run(run.pk, "worker-1")

        run.refresh_from_db()
        self.assertEqual(run.lease_owner, "")
        self.assertIsNone(run.lease_expires_at)


class WorkerCommandTests(AcquisitionTestMixin, TestCase):
    def test_worker_run_once_returns_false_when_queue_is_empty(self):
        worker = AcquisitionWorker(
            worker_id="idle-worker",
            orchestrator=self.orchestrator([LocalConnector()]),
            clock=MutableClock(),
        )

        self.assertFalse(worker.run_once())

    def test_management_command_accepts_once_poll_and_worker_id(self):
        output = StringIO()

        call_command(
            "run_acquisition_worker",
            "--once",
            "--poll-seconds",
            "0.01",
            "--worker-id",
            "command-worker",
            stdout=output,
        )

        self.assertIn("没有可领取的采集任务", output.getvalue())


class ConnectorRegistryFailureTests(TestCase):
    def test_registry_rejects_disabled_double_used_by_orchestrator(self):
        registry = ConnectorRegistry([DisabledConnector("disabled")])

        with self.assertRaises(ConnectorDisabled):
            registry.get("disabled")
