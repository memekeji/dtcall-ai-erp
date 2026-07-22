import json
import os
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.spider.models import (
    AcquisitionRun,
    AcquisitionTask,
    SourceCircuitState,
    SourceDocument,
)
from apps.spider.services.orchestrator import build_default_registry


STATUS_PRIORITY = {
    "ready": 0,
    "disabled": 1,
    "degraded": 2,
    "blocked": 3,
}


def _positive_env(name, default):
    try:
        value = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


class Command(BaseCommand):
    help = "检查客户采集来源和 Worker 的真实运行就绪状态"

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", dest="as_json")
        parser.add_argument(
            "--require",
            action="append",
            default=[],
            metavar="COMPONENT",
            help="要求 worker 或指定来源达到 ready；可重复使用",
        )
        parser.add_argument(
            "--heartbeat-minutes",
            type=int,
            default=_positive_env("ACQUISITION_WORKER_HEARTBEAT_MINUTES", 5),
        )
        parser.add_argument(
            "--source-fresh-days",
            type=int,
            default=_positive_env("ACQUISITION_SOURCE_FRESH_DAYS", 7),
        )

    def handle(self, *args, **options):
        if options["heartbeat_minutes"] <= 0:
            raise CommandError("--heartbeat-minutes 必须大于 0")
        if options["source_fresh_days"] <= 0:
            raise CommandError("--source-fresh-days 必须大于 0")

        now = timezone.now()
        worker = self._worker_status(
            now,
            timedelta(minutes=options["heartbeat_minutes"]),
        )
        registry = build_default_registry()
        try:
            sources = self._source_statuses(
                registry,
                now,
                timedelta(days=options["source_fresh_days"]),
            )
        finally:
            registry.close()

        statuses = [worker["status"]]
        statuses.extend(item["status"] for item in sources.values())
        report = {
            "status": max(statuses, key=STATUS_PRIORITY.get),
            "checked_at": now.isoformat(),
            "components": {"worker": worker, "sources": sources},
        }
        self._write_report(report, options["as_json"])
        self._enforce_required(report, options["require"])

    @staticmethod
    def _worker_status(now, freshness):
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

    @staticmethod
    def _source_statuses(registry, now, freshness):
        circuits = {
            item.source_key: item
            for item in SourceCircuitState.objects.all()
        }
        recent_keys = set(
            SourceDocument.objects.filter(
                status=SourceDocument.Status.EXTRACTED,
                observed_at__gte=now - freshness,
            ).values_list("source_key", flat=True)
        )
        result = {}
        for connector in registry.registered_connectors():
            source_key = connector.key
            health = connector.health_check()
            circuit = circuits.get(source_key)
            circuit_open = bool(
                circuit
                and circuit.state == SourceCircuitState.State.OPEN
                and (circuit.open_until is None or circuit.open_until > now)
            )
            if circuit_open:
                status = "blocked"
                detail = "来源熔断器已打开"
            elif not connector.enabled:
                status = "disabled"
                detail = health.detail or "来源未启用"
            elif not connector.compliance.allows_automated_access:
                status = "blocked"
                detail = "未声明允许自动化访问"
            elif not health.available:
                status = "blocked"
                detail = health.detail or "来源健康检查失败"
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
                "fields": list(connector.capabilities().fields),
            }
        return result

    def _write_report(self, report, as_json):
        if as_json:
            self.stdout.write(
                json.dumps(report, ensure_ascii=False, sort_keys=True)
            )
            return
        self.stdout.write(f"采集就绪状态: {report['status']}")
        worker = report["components"]["worker"]
        self.stdout.write(f"worker: {worker['status']} - {worker['detail']}")
        for key, item in report["components"]["sources"].items():
            self.stdout.write(f"{key}: {item['status']} - {item['detail']}")

    @staticmethod
    def _enforce_required(report, required):
        failed = []
        sources = report["components"]["sources"]
        for key in required:
            item = (
                report["components"]["worker"]
                if key == "worker"
                else sources.get(key)
            )
            if item is None:
                failed.append(f"{key}=unknown")
            elif item["status"] != "ready":
                failed.append(f"{key}={item['status']}")
        if failed:
            raise CommandError("必需采集组件未就绪: " + ", ".join(failed))
