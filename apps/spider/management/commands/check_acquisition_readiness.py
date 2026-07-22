import json
import os
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.spider.services.orchestrator import build_default_registry
from apps.spider.services.readiness import build_readiness_report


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
        registry = build_default_registry()
        try:
            report = build_readiness_report(
                registry,
                now=now,
                worker_freshness=timedelta(
                    minutes=options["heartbeat_minutes"]
                ),
                source_freshness=timedelta(days=options["source_fresh_days"]),
            )
        finally:
            registry.close()
        self._write_report(report, options["as_json"])
        self._enforce_required(report, options["require"])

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
