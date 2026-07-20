from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from types import MappingProxyType
from typing import Any, Mapping

from django.utils import timezone

from apps.spider.connectors.base import (
    ConnectorDisabled,
    ConnectorError,
    DiscoveredCandidate,
    InvalidSourceData,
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
    EnterpriseProfile,
    SourceDocument,
)
from apps.spider.services.evidence import ingest_evidence
from apps.spider.services.leases import (
    DEFAULT_LEASE_DURATION,
    LeaseOwnershipError,
    assert_lease_owner,
    claim_next_run,
    heartbeat,
    release_lease,
)
from apps.spider.services.public_pool import (
    ProfileNotQualified,
    import_qualified_profile,
)
from apps.spider.services.qualification import evaluate_qualification


logger = logging.getLogger(__name__)

DEFAULT_SOURCE_KEYS = (
    "registry-public",
    "icp-public",
    "tender-public",
    "recruitment-public",
    "website",
)
TERMINAL_STEP_STATUSES = {
    AcquisitionStep.Status.COMPLETED,
    AcquisitionStep.Status.SKIPPED,
    AcquisitionStep.Status.FAILED,
    AcquisitionStep.Status.CANCELLED,
}


class AcquisitionCancelled(RuntimeError):
    pass


def build_default_registry():
    return ConnectorRegistry(
        (
            RegistryPublicConnector(
                production_url="https://www.gsxt.gov.cn/",
                access_allowed=True,
            ),
            IcpPublicConnector(
                production_url="https://beian.miit.gov.cn/",
                access_allowed=True,
            ),
            TenderPublicConnector(
                production_url="https://www.ccgp.gov.cn/",
                access_allowed=True,
            ),
            RecruitmentPublicConnector(
                production_url="https://job.mohrss.gov.cn/",
                access_allowed=True,
            ),
            WebsiteConnector(),
        )
    )


def _json_value(value: Any):
    if isinstance(value, (Mapping, MappingProxyType)):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set, frozenset)):
        return [_json_value(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


class AcquisitionOrchestrator:
    def __init__(
        self,
        *,
        registry=None,
        clock=None,
        batch_size=25,
        lease_duration=DEFAULT_LEASE_DURATION,
        retry_base_seconds=30,
        max_retries=5,
        circuit_threshold=3,
        circuit_cooldown_seconds=300,
    ):
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        if retry_base_seconds <= 0:
            raise ValueError("retry_base_seconds must be positive")
        if max_retries <= 0:
            raise ValueError("max_retries must be positive")
        if circuit_threshold <= 0:
            raise ValueError("circuit_threshold must be positive")
        self.registry = registry or build_default_registry()
        self.clock = clock or timezone.now
        self.batch_size = int(batch_size)
        self.lease_duration = lease_duration
        self.retry_base_seconds = int(retry_base_seconds)
        self.max_retries = int(max_retries)
        self.circuit_threshold = int(circuit_threshold)
        self.circuit_cooldown_seconds = int(circuit_cooldown_seconds)

    def process_run(self, run_id: int, worker_id: str):
        assert_lease_owner(run_id, worker_id, now=self.clock())
        try:
            try:
                return self._process_claimed_run(run_id, worker_id)
            except AcquisitionCancelled:
                cancelled_runs = AcquisitionRun.objects.select_related("task")
                return cancelled_runs.get(pk=run_id)
        finally:
            release_lease(run_id, worker_id, now=self.clock())

    def _process_claimed_run(self, run_id: int, worker_id: str):
        run = AcquisitionRun.objects.select_related("task").get(pk=run_id)
        resume_post_collection = run.task.status in {
            AcquisitionTask.Status.ENRICHING,
            AcquisitionTask.Status.QUALIFYING,
        }
        self._start_task(run.task)
        self._raise_if_cancelled(run)

        if resume_post_collection:
            return self._finish_if_ready(run)

        self._ensure_steps(run)

        steps = run.steps.order_by("pk")
        for step in steps:
            if step.status in TERMINAL_STEP_STATUSES:
                continue
            has_schedule = step.next_run_at is not None
            step_is_delayed = has_schedule and step.next_run_at > self.clock()
            if step_is_delayed:
                continue
            self._renew(run.pk, worker_id)
            self._raise_if_cancelled(run)
            self._process_step(run, step, worker_id)

        run.refresh_from_db()
        self._raise_if_cancelled(run)
        return self._finish_if_ready(run)

    def _source_keys(self, task):
        configured = task.source_config.get("sources")
        if configured is None:
            return DEFAULT_SOURCE_KEYS
        if isinstance(configured, Mapping):
            enabled_sources = []
            for key, options in configured.items():
                if options is False or self._source_is_disabled(options):
                    continue
                enabled_sources.append(key)
            configured = enabled_sources
        if not isinstance(configured, (list, tuple)):
            raise ValueError("source_config.sources must be a list or mapping")
        result = []
        for item in configured:
            if self._source_is_disabled(item):
                continue
            key = item.get("key") if isinstance(item, Mapping) else item
            key = str(key or "").strip()
            if key and key not in result:
                result.append(key)
        return tuple(result)

    def _ensure_steps(self, run):
        for source_key in self._source_keys(run.task):
            AcquisitionStep.objects.get_or_create(
                run=run,
                source_key=source_key,
            )

    def _start_task(self, task):
        if task.status == AcquisitionTask.Status.QUEUED:
            task.transition_to(AcquisitionTask.Status.PLANNING)
        if task.status == AcquisitionTask.Status.PLANNING:
            task.transition_to(AcquisitionTask.Status.RUNNING)
        if task.status not in {
            AcquisitionTask.Status.RUNNING,
            AcquisitionTask.Status.ENRICHING,
            AcquisitionTask.Status.QUALIFYING,
        }:
            message = f"task {task.pk} cannot run from status {task.status}"
            raise RuntimeError(message)

    @staticmethod
    def _source_is_disabled(options):
        return isinstance(options, Mapping) and options.get("enabled") is False

    def _renew(self, run_id, worker_id):
        return heartbeat(
            run_id,
            worker_id,
            now=self.clock(),
            lease_duration=self.lease_duration,
        )

    def _raise_if_cancelled(self, run):
        cancel_requested_at = (
            AcquisitionRun.objects.filter(pk=run.pk)
            .values_list(
                "cancel_requested_at",
                flat=True,
            )
            .get()
        )
        if cancel_requested_at is None:
            return
        self._cancel(run)
        raise AcquisitionCancelled

    def _cancel(self, run):
        now = self.clock()
        run.steps.exclude(status__in=TERMINAL_STEP_STATUSES).update(
            status=AcquisitionStep.Status.CANCELLED,
            finished_at=now,
            next_run_at=None,
            updated_at=now,
        )
        AcquisitionRun.objects.filter(pk=run.pk).update(
            status=AcquisitionRun.Status.CANCELLED,
            finished_at=now,
            updated_at=now,
        )
        run.task.refresh_from_db()
        if run.task.status not in {
            AcquisitionTask.Status.COMPLETED,
            AcquisitionTask.Status.PARTIAL,
            AcquisitionTask.Status.FAILED,
            AcquisitionTask.Status.CANCELLED,
        }:
            run.task.transition_to(AcquisitionTask.Status.CANCELLED)

    def _process_step(self, run, step, worker_id):
        now = self.clock()
        stats = dict(step.stats or {})
        circuit = dict(stats.get("circuit") or {})
        if circuit.get("state") == "open":
            open_until = self._parse_datetime(circuit.get("open_until"))
            if open_until is not None and open_until > now:
                step.next_run_at = open_until
                step.save(update_fields={"next_run_at", "updated_at"})
                return

        step.status = AcquisitionStep.Status.RUNNING
        step.attempt += 1
        step.started_at = step.started_at or now
        step.next_run_at = None
        step.save(
            update_fields={
                "status",
                "attempt",
                "started_at",
                "next_run_at",
                "updated_at",
            }
        )

        try:
            connector = self.registry.get(step.source_key)
            pending_candidates = stats.pop("pending_candidates", [])
            if pending_candidates:
                restored = []
                for value in pending_candidates:
                    restored.append(self._deserialize_candidate(value))
                candidates = tuple(restored)
                next_cursor = stats.pop(
                    "pending_next_cursor",
                    step.cursor or None,
                )
                count_discovered = False
            else:
                candidates, next_cursor = connector.discover(
                    run.task.target_spec,
                    cursor=step.cursor or None,
                )
                candidates = tuple(candidates)
                count_discovered = True
            remaining = self._process_candidates(
                run,
                step,
                connector,
                candidates,
                worker_id,
                stats,
                count_discovered=count_discovered,
                pending_next_cursor=next_cursor,
            )
        except AcquisitionCancelled:
            raise
        except SourceRateLimited as exc:
            stats["rate_limited"] = int(stats.get("rate_limited", 0)) + 1
            self._schedule_retry(step, stats, exc, retry_after=exc.retry_after)
            return
        except RetryableSourceError as exc:
            self._schedule_retry(step, stats, exc)
            return
        except (ConnectorDisabled, SourceAccessRestricted) as exc:
            self._fail_step(step, stats, exc, reason="source_unavailable")
            return
        except (InvalidSourceData, ConnectorError) as exc:
            self._fail_step(step, stats, exc, reason="source_error")
            return
        except Exception as exc:
            logger.exception("采集步骤异常: run=%s step=%s", run.pk, step.pk)
            self._fail_step(step, stats, exc, reason="unexpected_error")
            return

        stats["circuit"] = {"state": "closed", "failures": 0}
        stats["retry_attempts"] = 0
        stats.pop("pending_candidates", None)
        stats.pop("pending_next_cursor", None)
        if remaining:
            stats["pending_candidates"] = [
                self._serialize_candidate(candidate) for candidate in remaining
            ]
            stats["pending_next_cursor"] = _json_value(next_cursor)
        if next_cursor is None:
            step.cursor = {}
        else:
            step.cursor = _json_value(next_cursor)
        step.stats = stats
        step.error = ""
        if remaining or next_cursor is not None:
            step.status = AcquisitionStep.Status.PENDING
            step.next_run_at = self.clock()
            step.finished_at = None
        else:
            failed = int(stats.get("failed", 0))
            processed = int(stats.get("processed", 0))
            step.status = (
                AcquisitionStep.Status.FAILED
                if failed and not processed
                else AcquisitionStep.Status.COMPLETED
            )
            step.next_run_at = None
            step.finished_at = self.clock()
        step.save(
            update_fields={
                "status",
                "cursor",
                "stats",
                "error",
                "next_run_at",
                "finished_at",
                "updated_at",
            }
        )

    def _process_candidates(
        self,
        run,
        step,
        connector,
        candidates,
        worker_id,
        stats,
        *,
        count_discovered,
        pending_next_cursor,
    ):
        queue = list(candidates)
        if count_discovered:
            stats["discovered"] = int(stats.get("discovered", 0)) + len(queue)
        processed_in_batch = 0
        while queue and processed_in_batch < self.batch_size:
            run.refresh_from_db(fields=["cancel_requested_at"])
            self._raise_if_cancelled(run)
            self._renew(run.pk, worker_id)
            candidate = queue.pop(0)
            try:
                document = connector.fetch(candidate)
                fields = connector.extract(document)
                result = ingest_evidence(
                    document,
                    fields,
                    source_record_key=candidate.source_record_key,
                )
                if result.document.step_id != step.pk:
                    document_id = result.document.pk
                    documents = SourceDocument.objects.filter(pk=document_id)
                    documents.update(
                        step=step,
                    )
                    result.document.step = step
                linked = connector.discover_from_document(document)
                queue.extend(linked)
                stats["processed"] = int(stats.get("processed", 0)) + 1
                if result.profile is not None:
                    stats["profiles"] = int(stats.get("profiles", 0)) + int(
                        not result.idempotent
                    )
            except SourceRateLimited:
                queue.insert(0, candidate)
                self._persist_pending_queue(
                    stats,
                    queue,
                    pending_next_cursor,
                )
                raise
            except RetryableSourceError:
                queue.insert(0, candidate)
                self._persist_pending_queue(
                    stats,
                    queue,
                    pending_next_cursor,
                )
                raise
            except (ConnectorError, ValueError, TypeError) as exc:
                stats["failed"] = int(stats.get("failed", 0)) + 1
                stats["last_candidate_error"] = str(exc)[:1000]
            processed_in_batch += 1
        return queue

    def _persist_pending_queue(self, stats, candidates, next_cursor):
        stats["pending_candidates"] = [
            self._serialize_candidate(candidate) for candidate in candidates
        ]
        stats["pending_next_cursor"] = _json_value(next_cursor)

    @staticmethod
    def _serialize_candidate(candidate):
        return {
            "source_key": candidate.source_key,
            "source_url": candidate.source_url,
            "source_record_key": candidate.source_record_key,
            "observed_at": candidate.observed_at.isoformat(),
            "metadata": _json_value(candidate.metadata),
        }

    @staticmethod
    def _deserialize_candidate(value):
        if not isinstance(value, Mapping):
            raise InvalidSourceData("persisted candidate must be a mapping")
        try:
            observed_at = datetime.fromisoformat(str(value["observed_at"]))
        except (KeyError, TypeError, ValueError) as exc:
            message = "persisted candidate has invalid time"
            raise InvalidSourceData(message) from exc
        return DiscoveredCandidate(
            source_key=str(value.get("source_key") or ""),
            source_url=str(value.get("source_url") or ""),
            source_record_key=str(value.get("source_record_key") or ""),
            observed_at=observed_at,
            metadata=value.get("metadata") or {},
        )

    def _schedule_retry(self, step, stats, exc, *, retry_after=None):
        failures = int((stats.get("circuit") or {}).get("failures", 0)) + 1
        stats["retries"] = int(stats.get("retries", 0)) + 1
        retry_attempts = int(stats.get("retry_attempts", 0)) + 1
        stats["retry_attempts"] = retry_attempts
        delay = self.retry_base_seconds * (2 ** max(0, retry_attempts - 1))
        retry_after_seconds = self._retry_after_seconds(retry_after)
        if retry_after_seconds is not None:
            delay = max(delay, retry_after_seconds)
        if failures >= self.circuit_threshold:
            delay = max(delay, self.circuit_cooldown_seconds)
            state = "open"
        else:
            state = "closed"
        next_run_at = self.clock() + timedelta(seconds=delay)
        stats["circuit"] = {
            "state": state,
            "failures": failures,
            "open_until": next_run_at.isoformat() if state == "open" else None,
        }

        step.status = (
            AcquisitionStep.Status.FAILED
            if retry_attempts >= self.max_retries
            else AcquisitionStep.Status.PENDING
        )
        step.stats = stats
        step.error = str(exc)[:2000]
        if step.status == AcquisitionStep.Status.FAILED:
            step.next_run_at = None
            step.finished_at = self.clock()
        else:
            step.next_run_at = next_run_at
            step.finished_at = None
        step.save(
            update_fields={
                "status",
                "stats",
                "error",
                "next_run_at",
                "finished_at",
                "updated_at",
            }
        )

    def _fail_step(self, step, stats, exc, *, reason):
        stats["failure_reason"] = reason
        stats["failed"] = int(stats.get("failed", 0)) + 1
        step.status = AcquisitionStep.Status.FAILED
        step.stats = stats
        step.error = str(exc)[:2000]
        step.next_run_at = None
        step.finished_at = self.clock()
        step.save(
            update_fields={
                "status",
                "stats",
                "error",
                "next_run_at",
                "finished_at",
                "updated_at",
            }
        )

    def _finish_if_ready(self, run):
        steps = tuple(run.steps.order_by("pk"))
        if not steps:
            now = self.clock()
            error = "没有启用的采集源"
            AcquisitionRun.objects.filter(pk=run.pk).update(
                status=AcquisitionRun.Status.FAILED,
                stats=self._aggregate_stats(steps),
                error=error,
                finished_at=now,
                updated_at=now,
            )
            run.task.refresh_from_db()
            run.task.transition_to(AcquisitionTask.Status.FAILED)
            AcquisitionTask.objects.filter(pk=run.task_id).update(
                next_run_at=None,
                updated_at=now,
            )
            run.refresh_from_db()
            return run
        if any(step.status not in TERMINAL_STEP_STATUSES for step in steps):
            self._update_run_stats(run, steps)
            return run

        run.task.refresh_from_db()
        if run.task.status == AcquisitionTask.Status.RUNNING:
            run.task.transition_to(AcquisitionTask.Status.ENRICHING)
        if run.task.status == AcquisitionTask.Status.ENRICHING:
            run.task.transition_to(AcquisitionTask.Status.QUALIFYING)

        qualification = self._qualify_profiles(run)
        qualification_failures = qualification["failed"]
        completed = []
        failed = []
        for step in steps:
            if step.status == AcquisitionStep.Status.COMPLETED:
                completed.append(step)
            elif step.status == AcquisitionStep.Status.FAILED:
                failed.append(step)
        candidate_failures = sum(
            int((step.stats or {}).get("failed", 0)) for step in steps
        )
        if (
            completed
            and not failed
            and not candidate_failures
            and not qualification_failures
        ):
            final_status = AcquisitionRun.Status.COMPLETED
            task_status = AcquisitionTask.Status.COMPLETED
        elif completed:
            final_status = AcquisitionRun.Status.PARTIAL
            task_status = AcquisitionTask.Status.PARTIAL
        else:
            final_status = AcquisitionRun.Status.FAILED
            task_status = AcquisitionTask.Status.FAILED

        now = self.clock()
        stats = self._aggregate_stats(steps)
        stats["qualification"] = qualification
        progress = {
            "documents": stats["documents"],
            "qualified": qualification["qualified"],
            "imported": qualification["imported"],
            "target": run.task.target_count,
        }
        AcquisitionRun.objects.filter(pk=run.pk).update(
            status=final_status,
            stats=stats,
            progress=progress,
            error=self._error_summary(steps),
            finished_at=now,
            updated_at=now,
        )
        run.task.transition_to(task_status)
        AcquisitionTask.objects.filter(pk=run.task_id).update(
            next_run_at=None,
            updated_at=now,
        )
        run.refresh_from_db()
        return run

    def _qualify_profiles(self, run):
        profiles = EnterpriseProfile.objects.filter(
            field_evidence__document__step__run=run,
        ).distinct()
        stats = {
            "evaluated": 0,
            "qualified": 0,
            "imported": 0,
            "unqualified": 0,
            "failed": 0,
        }
        for profile in profiles.iterator():
            run.refresh_from_db(fields=["cancel_requested_at"])
            self._raise_if_cancelled(run)
            try:
                stats["evaluated"] += 1
                decision = evaluate_qualification(profile)
                if decision.qualified:
                    stats["qualified"] += 1
                    import_qualified_profile(profile)
                    stats["imported"] += 1
                else:
                    stats["unqualified"] += 1
            except ProfileNotQualified:
                stats["failed"] += 1
            except Exception:
                stats["failed"] += 1
                logger.exception("企业准入处理失败: profile=%s", profile.pk)
        return stats

    def _update_run_stats(self, run, steps):
        now = self.clock()
        pending_times = []
        for step in steps:
            if step.next_run_at:
                pending_times.append(step.next_run_at)
        AcquisitionRun.objects.filter(pk=run.pk).update(
            stats=self._aggregate_stats(steps),
            updated_at=now,
        )
        AcquisitionTask.objects.filter(pk=run.task_id).update(
            next_run_at=min(pending_times) if pending_times else now,
            updated_at=now,
        )

    @staticmethod
    def _aggregate_stats(steps):
        completed_status = AcquisitionStep.Status.COMPLETED
        completed_steps = 0
        for step in steps:
            completed_steps += step.status == completed_status
        return {
            "steps": len(steps),
            "completed_steps": completed_steps,
            "failed_steps": sum(
                step.status == AcquisitionStep.Status.FAILED for step in steps
            ),
            "documents": sum(
                int((step.stats or {}).get("processed", 0)) for step in steps
            ),
        }

    @staticmethod
    def _error_summary(steps):
        errors = [step.error.strip() for step in steps if step.error.strip()]
        return "\n".join(errors)[:4000]

    def _retry_after_seconds(self, value):
        if value is None:
            return None
        try:
            return max(0, int(float(value)))
        except (TypeError, ValueError):
            pass
        try:
            retry_at = parsedate_to_datetime(str(value))
            current = self.clock()
            if timezone.is_naive(current) and timezone.is_aware(retry_at):
                retry_at = timezone.make_naive(
                    retry_at,
                    timezone.get_current_timezone(),
                )
            elif timezone.is_aware(current) and timezone.is_naive(retry_at):
                retry_at = timezone.make_aware(
                    retry_at,
                    timezone.get_current_timezone(),
                )
            return max(0, int((retry_at - current).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            return None

    @staticmethod
    def _parse_datetime(value):
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            return None
        return parsed


class AcquisitionWorker:
    def __init__(
        self,
        *,
        worker_id,
        orchestrator=None,
        clock=None,
        lease_duration=DEFAULT_LEASE_DURATION,
    ):
        self.worker_id = str(worker_id or "").strip()
        if not self.worker_id:
            raise ValueError("worker_id is required")
        self.clock = clock or timezone.now
        self.orchestrator = orchestrator or AcquisitionOrchestrator(
            clock=self.clock,
            lease_duration=lease_duration,
        )
        self.lease_duration = lease_duration

    def run_once(self):
        run = claim_next_run(
            self.worker_id,
            now=self.clock(),
            lease_duration=self.lease_duration,
        )
        if run is None:
            return False
        try:
            self.orchestrator.process_run(run.pk, self.worker_id)
        except AcquisitionCancelled:
            logger.info("采集运行已在安全边界取消: run=%s", run.pk)
        except LeaseOwnershipError:
            logger.warning("采集运行租约已丢失: run=%s", run.pk)
        return True

    def run_forever(self, *, poll_seconds=5.0):
        if poll_seconds <= 0:
            raise ValueError("poll_seconds must be positive")
        while True:
            if not self.run_once():
                time.sleep(poll_seconds)


Orchestrator = AcquisitionOrchestrator
Worker = AcquisitionWorker


__all__ = (
    "AcquisitionCancelled",
    "AcquisitionOrchestrator",
    "AcquisitionWorker",
    "Orchestrator",
    "Worker",
    "build_default_registry",
)
