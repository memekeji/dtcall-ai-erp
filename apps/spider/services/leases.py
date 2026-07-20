from __future__ import annotations

from datetime import timedelta

from django.db import connection, transaction
from django.db.models import F, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.spider.models import AcquisitionRun, AcquisitionTask


DEFAULT_LEASE_DURATION = timedelta(minutes=2)
CLAIMABLE_TASK_STATUSES = (
    AcquisitionTask.Status.QUEUED,
    AcquisitionTask.Status.PLANNING,
    AcquisitionTask.Status.RUNNING,
    AcquisitionTask.Status.ENRICHING,
    AcquisitionTask.Status.QUALIFYING,
)


class LeaseOwnershipError(RuntimeError):
    pass


def _now(value=None):
    return value or timezone.now()


def _claimable(now):
    return Q(status=AcquisitionRun.Status.PENDING) | (
        Q(status=AcquisitionRun.Status.RUNNING)
        & (
            Q(lease_owner="")
            | Q(lease_expires_at__isnull=True)
            | Q(lease_expires_at__lte=now)
        )
    )


def _claimable_runs(now):
    unscheduled = Q(task__next_run_at__isnull=True)
    scheduled_now = Q(task__next_run_at__lte=now)
    due_task = unscheduled | scheduled_now
    return (
        AcquisitionRun.objects.filter(
            _claimable(now),
            due_task,
            task__status__in=CLAIMABLE_TASK_STATUSES,
        )
        .select_related("task")
        .order_by("task__priority", "created_at", "pk")
    )


def _claim_values(worker_id, now, lease_duration, *, recovering):
    values = {
        "status": AcquisitionRun.Status.RUNNING,
        "lease_owner": worker_id,
        "lease_expires_at": now + lease_duration,
        "heartbeat_at": now,
        "started_at": Coalesce("started_at", now),
        "updated_at": now,
    }
    if recovering:
        values["attempt"] = F("attempt") + 1
    return values


def _due_queued_tasks(now):
    due = Q(next_run_at__isnull=True) | Q(next_run_at__lte=now)
    return (
        AcquisitionTask.objects.filter(
            due,
            status=AcquisitionTask.Status.QUEUED,
        )
        .exclude(
            runs__status__in=(
                AcquisitionRun.Status.PENDING,
                AcquisitionRun.Status.RUNNING,
            )
        )
        .order_by("priority", "created_at", "pk")
    )


def _materialize_queued_run(now, *, lock):
    tasks = _due_queued_tasks(now)
    if lock:
        tasks = tasks.select_for_update(skip_locked=True)
    task_id = tasks.values_list("pk", flat=True).first()
    if task_id is None:
        return None
    updated = AcquisitionTask.objects.filter(
        pk=task_id,
        status=AcquisitionTask.Status.QUEUED,
    ).update(
        status=AcquisitionTask.Status.PLANNING,
        updated_at=now,
    )
    if not updated:
        return None
    return AcquisitionRun.objects.create(
        task_id=task_id,
        status=AcquisitionRun.Status.PENDING,
    )


def _claim_locked(worker_id, now, lease_duration):
    run = _claimable_runs(now).select_for_update(skip_locked=True).first()
    if run is None:
        if _materialize_queued_run(now, lock=True) is None:
            return None
        run = _claimable_runs(now).select_for_update(skip_locked=True).first()
        if run is None:
            return None
    recovering = run.status == AcquisitionRun.Status.RUNNING
    AcquisitionRun.objects.filter(pk=run.pk).update(
        **_claim_values(
            worker_id,
            now,
            lease_duration,
            recovering=recovering,
        )
    )
    return AcquisitionRun.objects.select_related("task").get(pk=run.pk)


def _claim_compare_and_swap_candidates(worker_id, now, lease_duration):
    candidates = _claimable_runs(now).values_list("pk", "status")[:20]
    for run_id, status in candidates:
        predicate = AcquisitionRun.objects.filter(pk=run_id, status=status)
        if status == AcquisitionRun.Status.RUNNING:
            predicate = predicate.filter(
                Q(lease_owner="")
                | Q(lease_expires_at__isnull=True)
                | Q(lease_expires_at__lte=now)
            )
        updated = predicate.update(
            **_claim_values(
                worker_id,
                now,
                lease_duration,
                recovering=status == AcquisitionRun.Status.RUNNING,
            )
        )
        if updated:
            return AcquisitionRun.objects.select_related("task").get(pk=run_id)
    return None


def _claim_compare_and_swap(worker_id, now, lease_duration):
    claimed = _claim_compare_and_swap_candidates(
        worker_id,
        now,
        lease_duration,
    )
    if claimed is not None:
        return claimed
    if _materialize_queued_run(now, lock=False) is None:
        return None
    return _claim_compare_and_swap_candidates(worker_id, now, lease_duration)


def claim_next_run(
    worker_id: str,
    *,
    now=None,
    lease_duration: timedelta = DEFAULT_LEASE_DURATION,
):
    worker_id = str(worker_id or "").strip()
    if not worker_id:
        raise ValueError("worker_id is required")
    if lease_duration.total_seconds() <= 0:
        raise ValueError("lease_duration must be positive")
    now = _now(now)

    with transaction.atomic():
        if (
            connection.vendor in {"postgresql", "mysql"}
            and connection.features.has_select_for_update_skip_locked
        ):
            return _claim_locked(worker_id, now, lease_duration)
        return _claim_compare_and_swap(worker_id, now, lease_duration)


def assert_lease_owner(
    run_id: int,
    worker_id: str,
    generation: int,
    *,
    now=None,
):
    now = _now(now)
    try:
        run = AcquisitionRun.objects.select_related("task").get(
            pk=run_id,
            attempt=generation,
        )
    except AcquisitionRun.DoesNotExist as exc:
        raise LeaseOwnershipError("acquisition run does not exist") from exc
    if (
        run.status != AcquisitionRun.Status.RUNNING
        or run.lease_owner != worker_id
        or run.lease_expires_at is None
        or run.lease_expires_at <= now
    ):
        message = f'worker "{worker_id}" does not own an active lease'
        message += f" for run {run_id}"
        raise LeaseOwnershipError(message)
    return run


def heartbeat(
    run_id: int,
    worker_id: str,
    generation: int,
    *,
    now=None,
    lease_duration: timedelta = DEFAULT_LEASE_DURATION,
):
    now = _now(now)
    updated = AcquisitionRun.objects.filter(
        pk=run_id,
        status=AcquisitionRun.Status.RUNNING,
        lease_owner=worker_id,
        attempt=generation,
        lease_expires_at__gt=now,
    ).update(
        heartbeat_at=now,
        lease_expires_at=now + lease_duration,
        updated_at=now,
    )
    if not updated:
        raise LeaseOwnershipError(
            f'worker "{worker_id}" cannot renew lease for run {run_id}'
        )
    return AcquisitionRun.objects.select_related("task").get(pk=run_id)


def release_lease(
    run_id: int,
    worker_id: str,
    generation: int,
    *,
    now=None,
):
    now = _now(now)
    updated = AcquisitionRun.objects.filter(
        pk=run_id,
        lease_owner=worker_id,
        attempt=generation,
    ).update(
        lease_owner="",
        lease_expires_at=None,
        updated_at=now,
    )
    if not updated:
        raise LeaseOwnershipError(
            f'worker "{worker_id}" cannot release lease for run {run_id}'
        )
    return AcquisitionRun.objects.select_related("task").get(pk=run_id)


renew_lease = heartbeat


__all__ = (
    "DEFAULT_LEASE_DURATION",
    "LeaseOwnershipError",
    "assert_lease_owner",
    "claim_next_run",
    "heartbeat",
    "release_lease",
    "renew_lease",
)
