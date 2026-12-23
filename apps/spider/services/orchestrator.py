from __future__ import annotations

import logging
import json
import math
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from types import MappingProxyType
from typing import Any, Mapping

from django.db import transaction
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
    SourceCircuitState,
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
from apps.spider.services.readiness import build_readiness_report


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
DEFAULT_MAX_PENDING_CANDIDATES = 1000
DEFAULT_MAX_PENDING_BYTES = 1024 * 1024


class AcquisitionCancelled(RuntimeError):
    pass


class PendingQueueLimitError(InvalidSourceData):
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
        result = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise InvalidSourceData("JSON mapping keys must be strings")
            result[key] = _json_value(item)
        return result
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise InvalidSourceData("non-finite decimal is not valid JSON")
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise InvalidSourceData("non-finite float is not valid JSON")
        return value
    if value is None or isinstance(value, (bool, int, str)):
        return value
    raise InvalidSourceData(f"unsupported JSON value type: {type(value).__name__}")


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
        max_pending_candidates=DEFAULT_MAX_PENDING_CANDIDATES,
        max_pending_bytes=DEFAULT_MAX_PENDING_BYTES,
    ):
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        if retry_base_seconds <= 0:
            raise ValueError("retry_base_seconds must be positive")
        if max_retries <= 0:
            raise ValueError("max_retries must be positive")
        if circuit_threshold <= 0:
            raise ValueError("circuit_threshold must be positive")
        if max_pending_candidates <= 0:
            raise ValueError("max_pending_candidates must be positive")
        if max_pending_bytes <= 0:
            raise ValueError("max_pending_bytes must be positive")
        self.registry = registry or build_default_registry()
        self.clock = clock or timezone.now
        self.batch_size = int(batch_size)
        self.lease_duration = lease_duration
        self.retry_base_seconds = int(retry_base_seconds)
        self.max_retries = int(max_retries)
        self.circuit_threshold = int(circuit_threshold)
        self.circuit_cooldown_seconds = int(circuit_cooldown_seconds)
        self.max_pending_candidates = int(max_pending_candidates)
        self.max_pending_bytes = int(max_pending_bytes)

    def process_run(self, run_id: int, worker_id: str, generation: int):
        assert_lease_owner(
            run_id,
            worker_id,
            generation,
            now=self.clock(),
        )
        processing_error = None
        try:
            try:
                return self._process_claimed_run(
                    run_id,
                    worker_id,
                    generation,
                )
            except AcquisitionCancelled:
                cancelled_runs = AcquisitionRun.objects.select_related("task")
                return cancelled_runs.get(pk=run_id)
        except BaseException as exc:
            processing_error = exc
            raise
        finally:
            try:
                release_lease(
                    run_id,
                    worker_id,
                    generation,
                    now=self.clock(),
                )
            except LeaseOwnershipError as exc:
                if processing_error is None:
                    raise
                logger.warning(
                    "处理异常后释放租约失败，不覆盖原始异常: run=%s "
                    "worker=%s generation=%s error=%s",
                    run_id,
                    worker_id,
                    generation,
                    exc,
                )

    def close(self):
        self.registry.close()

    def _process_claimed_run(self, run_id, worker_id, generation):
        run = AcquisitionRun.objects.select_related("task").get(pk=run_id)
        resume_post_collection = run.task.status in {
            AcquisitionTask.Status.ENRICHING,
            AcquisitionTask.Status.QUALIFYING,
        }
        self._start_task(run, worker_id, generation)
        self._raise_if_cancelled(run, worker_id, generation)
        self._capture_readiness_snapshot(run, worker_id, generation)

        if resume_post_collection:
            return self._finish_if_ready(run, worker_id, generation)

        self._ensure_steps(run, worker_id, generation)

        steps = run.steps.order_by("pk")
        for step in steps:
            if step.status in TERMINAL_STEP_STATUSES:
                continue
            has_schedule = step.next_run_at is not None
            step_is_delayed = has_schedule and step.next_run_at > self.clock()
            if step_is_delayed:
                continue
            self._renew(run.pk, worker_id, generation)
            self._raise_if_cancelled(run, worker_id, generation)
            self._process_step(run, step, worker_id, generation)

        run.refresh_from_db()
        self._raise_if_cancelled(run, worker_id, generation)
        return self._finish_if_ready(run, worker_id, generation)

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

    def _ensure_steps(self, run, worker_id, generation):
        for source_key in self._source_keys(run.task):
            with transaction.atomic():
                self._lock_owned_run(run.pk, worker_id, generation)
                AcquisitionStep.objects.get_or_create(
                    run=run,
                    source_key=source_key,
                )

    def _capture_readiness_snapshot(self, run, worker_id, generation):
        if (run.stats or {}).get("readiness_snapshot"):
            return
        snapshot = build_readiness_report(self.registry, now=self.clock())
        with transaction.atomic():
            locked_run = self._lock_owned_run(run.pk, worker_id, generation)
            stats = dict(locked_run.stats or {})
            stats["readiness_snapshot"] = snapshot
            locked_run.stats = stats
            locked_run.save(update_fields={"stats", "updated_at"})
        run.stats = stats

    def _start_task(self, run, worker_id, generation):
        with transaction.atomic():
            self._lock_owned_run(run.pk, worker_id, generation)
            task = AcquisitionTask.objects.select_for_update().get(pk=run.task_id)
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
        run.task = task

    @staticmethod
    def _source_is_disabled(options):
        return isinstance(options, Mapping) and options.get("enabled") is False

    def _assert_owned(self, run_id, worker_id, generation):
        return assert_lease_owner(
            run_id,
            worker_id,
            generation,
            now=self.clock(),
        )

    def _lock_owned_run(self, run_id, worker_id, generation):
        now = self.clock()
        try:
            return AcquisitionRun.objects.select_for_update().get(
                pk=run_id,
                status=AcquisitionRun.Status.RUNNING,
                lease_owner=worker_id,
                attempt=generation,
                lease_expires_at__gt=now,
            )
        except AcquisitionRun.DoesNotExist as exc:
            raise LeaseOwnershipError(
                f'worker "{worker_id}" does not own generation '
                f"{generation} for run {run_id}"
            ) from exc

    def _save_step_fenced(
        self,
        run_id,
        worker_id,
        generation,
        step,
        update_fields,
    ):
        with transaction.atomic():
            self._lock_owned_run(run_id, worker_id, generation)
            step.save(update_fields=update_fields)

    def _ingest_evidence_fenced(
        self,
        run,
        step,
        worker_id,
        generation,
        document,
        fields,
        source_record_key,
    ):
        with transaction.atomic():
            self._lock_owned_run(run.pk, worker_id, generation)
            result = ingest_evidence(
                document,
                fields,
                source_record_key=source_record_key,
            )
            if result.document.step_id != step.pk:
                SourceDocument.objects.filter(pk=result.document.pk).update(step=step)
                result.document.step = step
            return result

    def _import_profile_fenced(
        self,
        run,
        worker_id,
        generation,
        profile,
    ):
        with transaction.atomic():
            self._lock_owned_run(run.pk, worker_id, generation)
            return import_qualified_profile(profile)

    def _renew(self, run_id, worker_id, generation):
        return heartbeat(
            run_id,
            worker_id,
            generation,
            now=self.clock(),
            lease_duration=self.lease_duration,
        )

    def _raise_if_cancelled(self, run, worker_id, generation):
        current = self._assert_owned(run.pk, worker_id, generation)
        cancel_requested_at = current.cancel_requested_at
        if cancel_requested_at is None:
            return
        self._cancel(run, worker_id, generation)
        raise AcquisitionCancelled

    def _cancel(self, run, worker_id, generation):
        with transaction.atomic():
            locked_run = self._lock_owned_run(
                run.pk,
                worker_id,
                generation,
            )
            task = AcquisitionTask.objects.select_for_update().get(
                pk=locked_run.task_id
            )
            self._cancel_locked(locked_run, task)

    def _cancel_locked(self, run, task):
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
        if task.status not in {
            AcquisitionTask.Status.COMPLETED,
            AcquisitionTask.Status.PARTIAL,
            AcquisitionTask.Status.FAILED,
            AcquisitionTask.Status.CANCELLED,
        }:
            task.transition_to(AcquisitionTask.Status.CANCELLED)

    def _process_step(self, run, step, worker_id, generation):
        self._assert_owned(run.pk, worker_id, generation)
        now = self.clock()
        stats = dict(step.stats or {})
        circuit = self._circuit_snapshot(step.source_key)
        if circuit is not None:
            stats["circuit"] = self._circuit_stats(circuit)
            if (
                circuit.state == SourceCircuitState.State.OPEN
                and circuit.open_until is not None
                and circuit.open_until > now
            ):
                stats["outcome"] = "unavailable"
                stats["suggestion"] = "等待来源熔断恢复后重试"
                self._assert_owned(run.pk, worker_id, generation)
                step.status = AcquisitionStep.Status.PENDING
                step.stats = stats
                step.error = circuit.last_error
                step.next_run_at = circuit.open_until
                step.finished_at = None
                self._save_step_fenced(
                    run.pk,
                    worker_id,
                    generation,
                    step,
                    {
                        "status",
                        "stats",
                        "error",
                        "next_run_at",
                        "finished_at",
                        "updated_at",
                    },
                )
                return

        self._assert_owned(run.pk, worker_id, generation)
        step.status = AcquisitionStep.Status.RUNNING
        step.attempt += 1
        step.started_at = step.started_at or now
        step.next_run_at = None
        self._save_step_fenced(
            run.pk,
            worker_id,
            generation,
            step,
            {
                "status",
                "attempt",
                "started_at",
                "next_run_at",
                "updated_at",
            },
        )

        try:
            connector = self.registry.get(step.source_key)
            pending_candidates = stats.pop("pending_candidates", [])
            if pending_candidates:
                next_cursor = stats.pop(
                    "pending_next_cursor",
                    step.cursor or None,
                )
                self._validate_serialized_queue(
                    pending_candidates,
                    next_cursor,
                )
                candidates = tuple(
                    self._deserialize_candidate(value) for value in pending_candidates
                )
                count_discovered = False
            else:
                candidates, next_cursor = connector.discover(
                    run.task.target_spec,
                    cursor=step.cursor or None,
                )
                self._assert_owned(run.pk, worker_id, generation)
                candidates = tuple(candidates)
                self._validate_pending_queue(candidates, next_cursor)
                count_discovered = True
            remaining = self._process_candidates(
                run,
                step,
                connector,
                candidates,
                worker_id,
                generation,
                stats,
                count_discovered=count_discovered,
                pending_next_cursor=next_cursor,
            )
        except AcquisitionCancelled:
            raise
        except LeaseOwnershipError:
            raise
        except PendingQueueLimitError as exc:
            stats.pop("pending_candidates", None)
            stats.pop("pending_next_cursor", None)
            self._assert_owned(run.pk, worker_id, generation)
            self._fail_step(
                run,
                step,
                worker_id,
                generation,
                stats,
                exc,
                reason="pending_queue_limit",
                record_circuit=False,
            )
            return
        except SourceRateLimited as exc:
            self._assert_owned(run.pk, worker_id, generation)
            stats["rate_limited"] = int(stats.get("rate_limited", 0)) + 1
            stats["failure_reason"] = "rate_limited"
            stats["outcome"] = "rate_limited"
            stats["suggestion"] = "等待来源限流窗口结束后自动重试"
            self._schedule_retry(
                run,
                step,
                worker_id,
                generation,
                stats,
                exc,
                retry_after=exc.retry_after,
            )
            return
        except RetryableSourceError as exc:
            self._assert_owned(run.pk, worker_id, generation)
            stats["failure_reason"] = "retryable_error"
            stats["outcome"] = "failed"
            stats["suggestion"] = "来源暂时异常，系统将按退避策略重试"
            self._schedule_retry(
                run,
                step,
                worker_id,
                generation,
                stats,
                exc,
            )
            return
        except (ConnectorDisabled, SourceAccessRestricted) as exc:
            self._assert_owned(run.pk, worker_id, generation)
            self._fail_step(
                run,
                step,
                worker_id,
                generation,
                stats,
                exc,
                reason="source_unavailable",
            )
            return
        except InvalidSourceData as exc:
            self._assert_owned(run.pk, worker_id, generation)
            self._fail_step(
                run,
                step,
                worker_id,
                generation,
                stats,
                exc,
                reason="invalid_data",
            )
            return
        except ConnectorError as exc:
            self._assert_owned(run.pk, worker_id, generation)
            self._fail_step(
                run,
                step,
                worker_id,
                generation,
                stats,
                exc,
                reason="source_error",
            )
            return
        except Exception as exc:
            self._assert_owned(run.pk, worker_id, generation)
            logger.exception("采集步骤异常: run=%s step=%s", run.pk, step.pk)
            self._fail_step(
                run,
                step,
                worker_id,
                generation,
                stats,
                exc,
                reason="unexpected_error",
            )
            return

        circuit = self._reset_circuit(
            run.pk,
            step.source_key,
            worker_id,
            generation,
        )
        stats["circuit"] = self._circuit_stats(circuit)
        stats["retry_attempts"] = 0
        stats.pop("pending_candidates", None)
        stats.pop("pending_next_cursor", None)
        if remaining:
            self._persist_pending_queue(stats, remaining, next_cursor)
        step.cursor = {} if next_cursor is None else _json_value(next_cursor)
        step.stats = stats
        step.error = ""
        if remaining or next_cursor is not None:
            step.status = AcquisitionStep.Status.PENDING
            step.next_run_at = self.clock()
            step.finished_at = None
        else:
            failed = int(stats.get("failed", 0))
            processed = int(stats.get("processed", 0))
            valid = int(stats.get("valid", stats.get("profiles", 0)))
            step.status = (
                AcquisitionStep.Status.FAILED
                if failed and not processed
                else AcquisitionStep.Status.COMPLETED
            )
            if processed and valid:
                stats["outcome"] = "success"
                stats["suggestion"] = ""
            elif processed:
                # 来源可用、请求成功，但解析出的有效记录数为 0
                stats["outcome"] = "no_data"
                stats["suggestion"] = (
                    "来源可用且请求成功，但本次未解析出有效记录，"
                    "请检查目标条件或来源数据覆盖范围"
                )
            else:
                stats["outcome"] = "empty"
                stats["suggestion"] = (
                    "当前来源没有匹配结果，请放宽目标条件或补充关键词"
                )
            step.next_run_at = None
            step.finished_at = self.clock()
        self._assert_owned(run.pk, worker_id, generation)
        self._save_step_fenced(
            run.pk,
            worker_id,
            generation,
            step,
            {
                "status",
                "cursor",
                "stats",
                "error",
                "next_run_at",
                "finished_at",
                "updated_at",
            },
        )

    def _process_candidates(
        self,
        run,
        step,
        connector,
        candidates,
        worker_id,
        generation,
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
            self._raise_if_cancelled(run, worker_id, generation)
            self._renew(run.pk, worker_id, generation)
            candidate = queue.pop(0)
            try:
                document = connector.fetch(candidate)
                self._assert_owned(run.pk, worker_id, generation)
                fields = connector.extract(document)
                self._assert_owned(run.pk, worker_id, generation)
                result = self._ingest_evidence_fenced(
                    run,
                    step,
                    worker_id,
                    generation,
                    document,
                    fields,
                    candidate.source_record_key,
                )
                linked = connector.discover_from_document(document)
                self._assert_owned(run.pk, worker_id, generation)
                queue.extend(linked)
                self._validate_pending_queue(queue, pending_next_cursor)
                stats["processed"] = int(stats.get("processed", 0)) + 1
                if result.profile is not None:
                    stats["valid"] = int(stats.get("valid", 0)) + 1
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
            except LeaseOwnershipError:
                raise
            except PendingQueueLimitError:
                raise
            except (ConnectorError, ValueError, TypeError) as exc:
                stats["failed"] = int(stats.get("failed", 0)) + 1
                stats["last_candidate_error"] = str(exc)[:1000]
            processed_in_batch += 1
        return queue

    def _persist_pending_queue(self, stats, candidates, next_cursor):
        serialized, serialized_cursor = self._serialized_queue(
            candidates,
            next_cursor,
        )
        stats["pending_candidates"] = serialized
        stats["pending_next_cursor"] = serialized_cursor

    def _validate_pending_queue(self, candidates, next_cursor):
        self._serialized_queue(candidates, next_cursor)

    def _validate_serialized_queue(self, candidates, next_cursor):
        normalized = [_json_value(candidate) for candidate in candidates]
        self._validate_queue_payload(normalized, _json_value(next_cursor))

    def _serialized_queue(self, candidates, next_cursor):
        serialized = [self._serialize_candidate(candidate) for candidate in candidates]
        serialized_cursor = _json_value(next_cursor)
        self._validate_queue_payload(serialized, serialized_cursor)
        return serialized, serialized_cursor

    def _validate_queue_payload(self, candidates, next_cursor):
        if len(candidates) > self.max_pending_candidates:
            raise PendingQueueLimitError("pending candidate queue exceeds count limit")
        payload = {
            "pending_candidates": candidates,
            "pending_next_cursor": next_cursor,
        }
        size = len(
            json.dumps(
                payload,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        if size > self.max_pending_bytes:
            raise PendingQueueLimitError("pending candidate queue exceeds byte limit")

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

    @staticmethod
    def _circuit_stats(circuit):
        return {
            "state": circuit.state,
            "failures": circuit.failures,
            "open_until": (
                circuit.open_until.isoformat() if circuit.open_until else None
            ),
        }

    @staticmethod
    def _circuit_snapshot(source_key):
        return SourceCircuitState.objects.filter(source_key=source_key).first()

    def _record_circuit_failure(
        self,
        run_id,
        source_key,
        worker_id,
        generation,
        exc,
    ):
        with transaction.atomic():
            self._lock_owned_run(run_id, worker_id, generation)
            circuit, _created = SourceCircuitState.objects.get_or_create(
                source_key=source_key
            )
            circuit = SourceCircuitState.objects.select_for_update().get(pk=circuit.pk)
            circuit.failures += 1
            if circuit.failures >= self.circuit_threshold:
                circuit.state = SourceCircuitState.State.OPEN
                circuit.open_until = self.clock() + timedelta(
                    seconds=self.circuit_cooldown_seconds
                )
            else:
                circuit.state = SourceCircuitState.State.CLOSED
                circuit.open_until = None
            circuit.last_error = str(exc)[:2000]
            circuit.save(
                update_fields={
                    "failures",
                    "state",
                    "open_until",
                    "last_error",
                    "updated_at",
                }
            )
            return circuit

    def _reset_circuit(self, run_id, source_key, worker_id, generation):
        with transaction.atomic():
            self._lock_owned_run(run_id, worker_id, generation)
            circuit, _created = SourceCircuitState.objects.get_or_create(
                source_key=source_key
            )
            circuit = SourceCircuitState.objects.select_for_update().get(pk=circuit.pk)
            circuit.failures = 0
            circuit.state = SourceCircuitState.State.CLOSED
            circuit.open_until = None
            circuit.last_error = ""
            circuit.save(
                update_fields={
                    "failures",
                    "state",
                    "open_until",
                    "last_error",
                    "updated_at",
                }
            )
            return circuit

    def _schedule_retry(
        self,
        run,
        step,
        worker_id,
        generation,
        stats,
        exc,
        *,
        retry_after=None,
    ):
        circuit = self._record_circuit_failure(
            run.pk,
            step.source_key,
            worker_id,
            generation,
            exc,
        )
        stats["retries"] = int(stats.get("retries", 0)) + 1
        retry_attempts = int(stats.get("retry_attempts", 0)) + 1
        stats["retry_attempts"] = retry_attempts
        delay = self.retry_base_seconds * (2 ** max(0, retry_attempts - 1))
        retry_after_seconds = self._retry_after_seconds(retry_after)
        if retry_after_seconds is not None:
            delay = max(delay, retry_after_seconds)
        next_run_at = self.clock() + timedelta(seconds=delay)
        if circuit.open_until is not None:
            next_run_at = max(next_run_at, circuit.open_until)
        stats["circuit"] = self._circuit_stats(circuit)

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
        self._assert_owned(run.pk, worker_id, generation)
        self._save_step_fenced(
            run.pk,
            worker_id,
            generation,
            step,
            {
                "status",
                "stats",
                "error",
                "next_run_at",
                "finished_at",
                "updated_at",
            },
        )

    def _fail_step(
        self,
        run,
        step,
        worker_id,
        generation,
        stats,
        exc,
        *,
        reason,
        record_circuit=True,
    ):
        if record_circuit:
            circuit = self._record_circuit_failure(
                run.pk,
                step.source_key,
                worker_id,
                generation,
                exc,
            )
            stats["circuit"] = self._circuit_stats(circuit)
        stats["failure_reason"] = reason
        stats["outcome"] = {
            "source_unavailable": "unavailable",
            "rate_limited": "rate_limited",
            "invalid_data": "invalid_data",
            "pending_queue_limit": "invalid_data",
        }.get(reason, "failed")
        stats["suggestion"] = {
            "source_unavailable": "检查来源授权、访问策略或更换同类公开来源",
            "rate_limited": "等待来源限流窗口结束后重试",
            "invalid_data": "检查来源响应格式并更新连接器解析规则",
            "pending_queue_limit": "缩小目标范围或降低单次来源返回数量后重试",
        }.get(reason, "检查来源运行日志和网络连通性后重试")
        stats["failed"] = int(stats.get("failed", 0)) + 1
        step.status = AcquisitionStep.Status.FAILED
        step.stats = stats
        step.error = str(exc)[:2000]
        step.next_run_at = None
        step.finished_at = self.clock()
        self._assert_owned(run.pk, worker_id, generation)
        self._save_step_fenced(
            run.pk,
            worker_id,
            generation,
            step,
            {
                "status",
                "stats",
                "error",
                "next_run_at",
                "finished_at",
                "updated_at",
            },
        )

    def _finish_if_ready(self, run, worker_id, generation):
        steps = tuple(run.steps.order_by("pk"))
        if not steps:
            return self._commit_terminal(
                run,
                worker_id,
                generation,
                run_status=AcquisitionRun.Status.FAILED,
                task_status=AcquisitionTask.Status.FAILED,
                stats=self._aggregate_stats(steps, run.stats),
                progress={},
                error="没有启用的采集源",
            )
        if any(step.status not in TERMINAL_STEP_STATUSES for step in steps):
            self._update_run_stats(run, steps, worker_id, generation)
            return run

        self._prepare_qualification(run, worker_id, generation)
        self._raise_if_cancelled(run, worker_id, generation)
        qualification = self._qualify_profiles(run, worker_id, generation)
        self._raise_if_cancelled(run, worker_id, generation)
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
        aggregate = self._aggregate_stats(steps, run.stats)
        documents = aggregate["documents"]
        outcomes = aggregate["outcomes"]
        all_sources_successful = bool(outcomes) and set(outcomes) == {"success"}
        if (
            documents
            and all_sources_successful
            and not failed
            and not candidate_failures
            and not qualification_failures
        ):
            final_status = AcquisitionRun.Status.COMPLETED
            task_status = AcquisitionTask.Status.COMPLETED
        elif documents:
            final_status = AcquisitionRun.Status.PARTIAL
            task_status = AcquisitionTask.Status.PARTIAL
        else:
            final_status = AcquisitionRun.Status.FAILED
            task_status = AcquisitionTask.Status.FAILED

        stats = aggregate
        stats["qualification"] = qualification
        stats["fallback_suggestions"] = self._fallback_suggestions(
            steps,
            stats,
            qualification,
        )
        progress = {
            "documents": stats["documents"],
            "qualified": qualification["qualified"],
            "imported": qualification["imported"],
            "target": run.task.target_count,
        }
        return self._commit_terminal(
            run,
            worker_id,
            generation,
            run_status=final_status,
            task_status=task_status,
            stats=stats,
            progress=progress,
            error=self._error_summary(steps, stats),
        )

    def _prepare_qualification(self, run, worker_id, generation):
        with transaction.atomic():
            locked_run = self._lock_owned_run(
                run.pk,
                worker_id,
                generation,
            )
            task = AcquisitionTask.objects.select_for_update().get(
                pk=locked_run.task_id
            )
            if locked_run.cancel_requested_at is not None:
                self._cancel_locked(locked_run, task)
                raise AcquisitionCancelled
            if task.status == AcquisitionTask.Status.RUNNING:
                task.transition_to(AcquisitionTask.Status.ENRICHING)
            if task.status == AcquisitionTask.Status.ENRICHING:
                task.transition_to(AcquisitionTask.Status.QUALIFYING)
        run.task = task

    def _commit_terminal(
        self,
        run,
        worker_id,
        generation,
        *,
        run_status,
        task_status,
        stats,
        progress,
        error,
    ):
        with transaction.atomic():
            locked_run = self._lock_owned_run(
                run.pk,
                worker_id,
                generation,
            )
            task = AcquisitionTask.objects.select_for_update().get(
                pk=locked_run.task_id
            )
            if locked_run.cancel_requested_at is not None:
                self._cancel_locked(locked_run, task)
                raise AcquisitionCancelled
            now = self.clock()
            updated = AcquisitionRun.objects.filter(
                pk=locked_run.pk,
                status=AcquisitionRun.Status.RUNNING,
                lease_owner=worker_id,
                attempt=generation,
                lease_expires_at__gt=now,
            ).update(
                status=run_status,
                stats=stats,
                progress=progress,
                error=error,
                finished_at=now,
                updated_at=now,
            )
            if not updated:
                raise LeaseOwnershipError(
                    f"lease lost before terminal update for run {run.pk}"
                )
            task.transition_to(task_status)
            AcquisitionTask.objects.filter(pk=task.pk).update(
                next_run_at=None,
                updated_at=now,
            )
        run.refresh_from_db()
        return run

    def _qualify_profiles(self, run, worker_id, generation):
        profiles = EnterpriseProfile.objects.filter(
            field_evidence__document__step__run=run,
        ).distinct()
        stats = {
            "evaluated": 0,
            "qualified": 0,
            "imported": 0,
            "unqualified": 0,
            "failed": 0,
            "missing_groups": {},
            "next_connectors": [],
        }
        for profile in profiles.iterator():
            self._raise_if_cancelled(run, worker_id, generation)
            try:
                decision = evaluate_qualification(profile)
                self._assert_owned(run.pk, worker_id, generation)
                self._raise_if_cancelled(run, worker_id, generation)
                stats["evaluated"] += 1
                for group in decision.missing_groups:
                    stats["missing_groups"][group] = (
                        int(stats["missing_groups"].get(group, 0)) + 1
                    )
                for connector in decision.next_connectors:
                    if connector not in stats["next_connectors"]:
                        stats["next_connectors"].append(connector)
                if decision.qualified:
                    stats["qualified"] += 1
                    self._assert_owned(run.pk, worker_id, generation)
                    self._import_profile_fenced(
                        run,
                        worker_id,
                        generation,
                        profile,
                    )
                    self._assert_owned(run.pk, worker_id, generation)
                    self._raise_if_cancelled(run, worker_id, generation)
                    stats["imported"] += 1
                else:
                    stats["unqualified"] += 1
            except (LeaseOwnershipError, AcquisitionCancelled):
                raise
            except ProfileNotQualified:
                stats["failed"] += 1
            except Exception:
                stats["failed"] += 1
                logger.exception("企业准入处理失败: profile=%s", profile.pk)
        return stats

    def _update_run_stats(self, run, steps, worker_id, generation):
        pending_times = []
        for step in steps:
            if step.next_run_at:
                pending_times.append(step.next_run_at)
        with transaction.atomic():
            locked_run = self._lock_owned_run(
                run.pk,
                worker_id,
                generation,
            )
            AcquisitionTask.objects.select_for_update().get(pk=locked_run.task_id)
            now = self.clock()
            AcquisitionRun.objects.filter(
                pk=locked_run.pk,
                status=AcquisitionRun.Status.RUNNING,
                lease_owner=worker_id,
                attempt=generation,
                lease_expires_at__gt=now,
            ).update(
                stats=self._aggregate_stats(steps, locked_run.stats),
                updated_at=now,
            )
            AcquisitionTask.objects.filter(pk=run.task_id).update(
                next_run_at=min(pending_times) if pending_times else now,
                updated_at=now,
            )

    @classmethod
    def _aggregate_stats(cls, steps, existing_stats=None):
        completed_status = AcquisitionStep.Status.COMPLETED
        completed_steps = 0
        for step in steps:
            completed_steps += step.status == completed_status
        outcomes = {}
        for step in steps:
            outcome = cls._step_outcome(step)
            if outcome:
                outcomes[outcome] = outcomes.get(outcome, 0) + 1
        result = {
            "steps": len(steps),
            "completed_steps": completed_steps,
            "failed_steps": sum(
                step.status == AcquisitionStep.Status.FAILED for step in steps
            ),
            "documents": sum(
                int((step.stats or {}).get("processed", 0)) for step in steps
            ),
            "outcomes": outcomes,
        }

        snapshot = dict(existing_stats or {}).get("readiness_snapshot")
        if snapshot:
            result["readiness_snapshot"] = snapshot
        return result

    @staticmethod
    def _step_outcome(step):
        stats = step.stats or {}
        explicit = stats.get("outcome")
        if explicit in {
            "success",
            "empty",
            "no_data",
            "unavailable",
            "rate_limited",
            "invalid_data",
            "failed",
        }:
            return explicit
        if step.status == AcquisitionStep.Status.COMPLETED:
            processed = int(stats.get("processed", 0))
            # Only classify as no_data when the new 'valid' counter was written
            # (i.e. the step ran through the updated _process_candidates path).
            # Older/test stats with only 'processed' keep the previous "success" semantics.
            if "valid" in stats or "profiles" in stats:
                valid = int(stats.get("valid", stats.get("profiles", 0)))
                if processed and valid:
                    return "success"
                if processed:
                    return "no_data"
            elif processed:
                return "success"
            return "empty"
        if step.status not in TERMINAL_STEP_STATUSES:
            return ""
        reason = stats.get("failure_reason")
        return {
            "source_unavailable": "unavailable",
            "rate_limited": "rate_limited",
            "invalid_data": "invalid_data",
        }.get(reason, "failed")

    @classmethod
    def _fallback_suggestions(cls, steps, stats, qualification):
        suggestions = []
        if not stats.get("documents"):
            suggestions.append("未采集到匹配企业，请补充地区、行业或企业关键词后重试")
        for step in steps:
            outcome = cls._step_outcome(step)
            if outcome in {"unavailable", "rate_limited", "invalid_data", "failed"}:
                detail = (step.stats or {}).get("suggestion") or "检查来源后重试"
                suggestions.append(f"{step.source_key}：{detail}")
        connector_names = qualification.get("next_connectors") or []
        if connector_names:
            suggestions.append("建议继续补采来源：" + "、".join(connector_names))
        return list(dict.fromkeys(suggestions))[:10]

    @staticmethod
    def _error_summary(steps, stats=None):
        errors = [step.error.strip() for step in steps if step.error.strip()]
        if stats and not stats.get("documents"):
            errors.insert(0, "所有来源均未采集到可用企业数据")
        suggestions = (stats or {}).get("fallback_suggestions") or []
        if suggestions:
            errors.append("建议：" + "；".join(suggestions))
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
        from apps.system.deployment import require_capability
        require_capability('acquisition')
        run = claim_next_run(
            self.worker_id,
            now=self.clock(),
            lease_duration=self.lease_duration,
        )
        if run is None:
            return False
        try:
            self.orchestrator.process_run(
                run.pk,
                self.worker_id,
                generation=run.attempt,
            )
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

    def close(self):
        self.orchestrator.close()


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
