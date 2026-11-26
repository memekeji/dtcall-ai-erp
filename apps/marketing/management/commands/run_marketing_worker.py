import time
import uuid

from django.core.management.base import BaseCommand

from apps.marketing.services.worker import MarketingWorker


class Command(BaseCommand):
    help = "运行营销触达 Worker。"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="处理当前到期任务后退出。")
        parser.add_argument("--poll-interval", type=float, default=2.0)
        parser.add_argument("--worker-id", default=f"marketing-{uuid.uuid4().hex[:12]}")

    def handle(self, *args, **options):
        worker = MarketingWorker(worker_id=options["worker_id"])
        if options["once"]:
            processed = worker.run_until_idle()
            self.stdout.write(self.style.SUCCESS(f"营销 Worker 完成，本次处理 {processed} 个任务。"))
            return
        while True:
            if not worker.run_once():
                time.sleep(max(0.1, options["poll_interval"]))
