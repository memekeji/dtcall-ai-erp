import os
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.spider.models import SourceDocument


def _retention_days():
    try:
        value = int(os.environ.get("SOURCE_DOCUMENT_RETENTION_DAYS", "90"))
    except (TypeError, ValueError):
        return 90
    return value if value > 0 else 90


class Command(BaseCommand):
    help = "清理到期来源文档原文，同时保留身份哈希、状态和证据关系"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=_retention_days())
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        days = options["days"]
        if days <= 0:
            raise CommandError("--days 必须大于 0")
        cutoff = timezone.now() - timedelta(days=days)
        queryset = SourceDocument.objects.filter(created_at__lt=cutoff).filter(
            Q(content_text__gt="") | ~Q(metadata={})
        )
        count = queryset.count()
        if not options["dry_run"]:
            with transaction.atomic():
                queryset.update(content_text="", metadata={})
        action = "将清理" if options["dry_run"] else "已清理"
        self.stdout.write(self.style.SUCCESS(f"{action} {count} 条来源文档原文"))
