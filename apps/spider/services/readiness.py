from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from apps.spider.models import (
    AcquisitionRun,
    AcquisitionTask,
    SourceCircuitState,
    SourceDocument,
)


STATUS_PRIORITY = {
    "ready": 0,
    "disabled": 1,
    "degraded": 2,
    "blocked": 3,
}


def worker_status(now, freshness):
    running = AcquisitionRun.objects.filter(
        status=AcquisitionRun.Status.RUNNING
    ).order_by("-heartbeat_at").first()
    queued = AcquisitionTask.objects.filter(
        status__in=[
            AcquisitionTask.Status.QUEUED,
            AcquisitionTask.Status.PLANNING,
            AcquisitionTask.Status.RUNNING,
            AcquisitionTask.Status.ENRICHING,
            AcquisitionTask.Status.QUALIFYING,
        ]
    ).count()
    heartbeat = running.heartbeat_at if running else None
    lease_valid = bool(
        running
        and running.lease_expires_at
        and running.lease_expires_at > now
    )
    if heartbeat and heartbeat >= now - freshness and lease_valid:
        status = "ready"
        detail = "检测到有效 Worker 心跳和租约"
    elif queued or running:
        status = "blocked"
        detail = "存在待处理任务，但未检测到有效 Worker 心跳"
    else:
        status = "degraded"
        detail = "队列为空，尚未观察到活动 Worker"
    return {
        "status": status,
        "detail": detail,
        "queued_or_running_tasks": queued,
        "heartbeat_at": heartbeat.isoformat() if heartbeat else None,
    }


def source_statuses(registry, now, freshness):
    circuits = {item.source_key: item for item in SourceCircuitState.objects.all()}
    recent_keys = set(
        SourceDocument.objects.filter(
            status=SourceDocument.Status.EXTRACTED,
            observed_at__gte=now - freshness,
        ).values_list("source_key", flat=True)
    )
    result = {}
    for connector in registry.registered_connectors():
        source_key = connector.key
        circuit = circuits.get(source_key)
        circuit_open = bool(
            circuit
            and circuit.state == SourceCircuitState.State.OPEN
            and (circuit.open_until is None or circuit.open_until > now)
        )
        try:
            health = connector.health_check()
            health_available = health.available
            health_detail = health.detail
        except Exception as exc:
            health_available = False
            health_detail = f"健康检查异常：{exc}"
        try:
            fields = list(connector.capabilities().fields)
        except Exception:
            fields = []
        if circuit_open:
            status = "blocked"
            detail = "来源熔断器已打开"
        elif not connector.enabled:
            status = "disabled"
            detail = health_detail or "来源未启用"
        elif not connector.compliance.allows_automated_access:
            status = "blocked"
            detail = "未声明允许自动化访问"
        elif not health_available:
            status = "blocked"
            detail = health_detail or "来源健康检查失败"
        elif source_key in recent_keys:
            status = "ready"
            detail = "连接器可用且近期存在成功提取记录"
        else:
            status = "degraded"
            detail = "连接器可用，但近期无成功提取证据"
        result[source_key] = {
            "status": status,
            "detail": detail,
            "terms_url": connector.compliance.terms_url,
            "fields": fields,
        }
    return result


def build_readiness_report(
    registry,
    *,
    now=None,
    worker_freshness=timedelta(minutes=5),
    source_freshness=timedelta(days=7),
):
    now = now or timezone.now()
    worker = worker_status(now, worker_freshness)
    sources = source_statuses(registry, now, source_freshness)
    statuses = [worker["status"], *(item["status"] for item in sources.values())]
    return {
        "status": max(statuses, key=STATUS_PRIORITY.get),
        "checked_at": now.isoformat(),
        "components": {"worker": worker, "sources": sources},
    }


__all__ = (
    "STATUS_PRIORITY",
    "build_readiness_report",
    "source_statuses",
    "worker_status",
)
