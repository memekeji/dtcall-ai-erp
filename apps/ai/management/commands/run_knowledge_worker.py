import socket
import time

from django.core.management.base import BaseCommand

from apps.ai.services.knowledge_ingestion import KnowledgeIndexWorker


class Command(BaseCommand):
    help = '运行知识库索引任务 Worker'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')
        parser.add_argument('--poll-seconds', type=float, default=2.0)
        parser.add_argument('--worker-id', default='')

    def handle(self, *args, **options):
        worker_id = options['worker_id'] or f'{socket.gethostname()}-knowledge'
        worker = KnowledgeIndexWorker()
        while True:
            job = worker.run_once(worker_id)
            if job:
                self.stdout.write(f'job={job.pk} status={job.status}')
            if options['once']:
                return
            if not job:
                time.sleep(max(0.2, options['poll_seconds']))
