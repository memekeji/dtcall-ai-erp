import os
import socket

from django.core.management.base import BaseCommand, CommandError

from apps.spider.services.orchestrator import AcquisitionWorker


def default_worker_id():
    return f"{socket.gethostname()}:{os.getpid()}"


class Command(BaseCommand):
    help = "运行可恢复客户采集 Worker"

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="领取并处理至多一个运行后退出",
        )
        parser.add_argument(
            "--poll-seconds",
            type=float,
            default=5.0,
            help="队列为空时的轮询间隔秒数",
        )
        parser.add_argument(
            "--worker-id",
            default=default_worker_id(),
            help="当前 Worker 的稳定租约标识",
        )

    def handle(self, *args, **options):
        poll_seconds = float(options["poll_seconds"])
        if poll_seconds <= 0:
            raise CommandError("--poll-seconds 必须大于 0")
        worker_id = str(options["worker_id"] or "").strip()
        if not worker_id:
            raise CommandError("--worker-id 不能为空")

        worker = AcquisitionWorker(worker_id=worker_id)
        try:
            if options["once"]:
                if worker.run_once():
                    self.stdout.write(self.style.SUCCESS("采集任务处理完成"))
                else:
                    self.stdout.write("没有可领取的采集任务")
                return

            self.stdout.write(
                self.style.SUCCESS(f"客户采集 Worker 已启动: {worker_id}")
            )
            try:
                worker.run_forever(poll_seconds=poll_seconds)
            except KeyboardInterrupt:
                self.stdout.write("客户采集 Worker 已停止")
        finally:
            worker.close()
