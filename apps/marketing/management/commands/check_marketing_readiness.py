import json
import os
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.ai.models import AIModelConfig
from apps.marketing.models import (
    ChannelCredential,
    MarketingCampaign,
    MarketingJourneyStep,
    OutreachTask,
)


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
    help = "检查营销 AI、渠道和 Worker 的真实运行就绪状态"

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", dest="as_json")
        parser.add_argument(
            "--require",
            action="append",
            default=[],
            metavar="COMPONENT",
            help="要求 worker、ai 或渠道达到 ready；可重复使用",
        )
        parser.add_argument(
            "--worker-fresh-minutes",
            type=int,
            default=_positive_env("MARKETING_WORKER_FRESH_MINUTES", 5),
        )

    def handle(self, *args, **options):
        if options["worker_fresh_minutes"] <= 0:
            raise CommandError("--worker-fresh-minutes 必须大于 0")
        now = timezone.now()
        channels = self._channel_statuses()
        worker = self._worker_status(
            now,
            timedelta(minutes=options["worker_fresh_minutes"]),
        )
        ai_enabled = AIModelConfig.objects.filter(is_active=True).exists()
        ai = {
            "status": "ready" if ai_enabled else "disabled",
            "detail": "存在启用的 AI 模型" if ai_enabled else "未启用 AI 模型",
        }
        statuses = [worker["status"], ai["status"]]
        statuses.extend(item["status"] for item in channels.values())
        report = {
            "status": max(statuses, key=STATUS_PRIORITY.get),
            "checked_at": now.isoformat(),
            "components": {
                "worker": worker,
                "ai": ai,
                "channels": channels,
            },
        }
        self._write_report(report, options["as_json"])
        self._enforce_required(report, options["require"])

    @staticmethod
    def _channel_statuses():
        result = {}
        for channel in MarketingJourneyStep.Channel.values:
            credentials = ChannelCredential.objects.filter(channel=channel)
            live = credentials.filter(
                status=ChannelCredential.Status.LIVE_VERIFIED,
                last_live_test_at__isnull=False,
            ).order_by("-last_live_test_at").first()
            verified = credentials.filter(
                status=ChannelCredential.Status.LIVE_VERIFIED
            ).exists()
            configured = credentials.filter(
                status=ChannelCredential.Status.CONFIGURATION_VALID
            ).exists()
            errored = credentials.filter(
                status=ChannelCredential.Status.ERROR
            ).exists()
            if live:
                status = "ready"
                detail = "真实渠道已验证且已完成受控试发"
            elif verified:
                status = "degraded"
                detail = "渠道健康检查通过，但尚无受控试发证据"
            elif configured:
                status = "degraded"
                detail = "配置有效，但尚未完成真实渠道验证"
            elif errored:
                status = "blocked"
                detail = "渠道凭证验证失败"
            else:
                status = "disabled"
                detail = "渠道未配置或已停用"
            result[channel] = {
                "status": status,
                "detail": detail,
                "last_live_test_at": (
                    live.last_live_test_at.isoformat() if live else None
                ),
            }
        return result

    @staticmethod
    def _worker_status(now, freshness):
        running_campaigns = MarketingCampaign.objects.filter(
            status=MarketingCampaign.Status.RUNNING
        ).count()
        active_task = OutreachTask.objects.filter(
            status=OutreachTask.Status.SENDING,
            lease_expires_at__gt=now,
            updated_at__gte=now - freshness,
        ).order_by("-updated_at").first()
        if active_task:
            status = "ready"
            detail = "检测到营销 Worker 的有效任务租约"
        elif running_campaigns:
            status = "blocked"
            detail = "存在运行中活动，但未检测到有效 Worker 租约"
        else:
            status = "degraded"
            detail = "没有运行中活动，尚未观察到 Worker 租约"
        return {
            "status": status,
            "detail": detail,
            "running_campaigns": running_campaigns,
            "last_activity_at": (
                active_task.updated_at.isoformat() if active_task else None
            ),
        }

    def _write_report(self, report, as_json):
        if as_json:
            self.stdout.write(
                json.dumps(report, ensure_ascii=False, sort_keys=True)
            )
            return
        self.stdout.write(f"营销就绪状态: {report['status']}")
        for key in ("worker", "ai"):
            item = report["components"][key]
            self.stdout.write(f"{key}: {item['status']} - {item['detail']}")
        for key, item in report["components"]["channels"].items():
            self.stdout.write(f"{key}: {item['status']} - {item['detail']}")

    @staticmethod
    def _enforce_required(report, required):
        failed = []
        components = report["components"]
        for key in required:
            item = components.get(key) or components["channels"].get(key)
            if item is None:
                failed.append(f"{key}=unknown")
            elif item["status"] != "ready":
                failed.append(f"{key}={item['status']}")
        if failed:
            raise CommandError("必需营销组件未就绪: " + ", ".join(failed))
