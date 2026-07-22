import os
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.marketing.models import ChannelWebhookEvent


def _retention_days():
    try:
        value = int(os.environ.get("MARKETING_WEBHOOK_RETENTION_DAYS", "30"))
    except (TypeError, ValueError):
        return 30
    return value if value > 0 else 30


class Command(BaseCommand):
    help = "清理到期 Webhook 原始 payload，同时保留投递审计摘要"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=_retention_days())
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        days = options["days"]
        if days <= 0:
            raise CommandError("--days 必须大于 0")
        cutoff = timezone.now() - timedelta(days=days)
        queryset = ChannelWebhookEvent.objects.filter(
            created_at__lt=cutoff
        ).exclude(payload={})
        count = queryset.count()
        if not options["dry_run"]:
            with transaction.atomic():
                queryset.update(payload={})
        action = "将清理" if options["dry_run"] else "已清理"
        self.stdout.write(self.style.SUCCESS(f"{action} {count} 条 Webhook 原文"))
