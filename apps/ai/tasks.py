"""
Celery 周期任务：知识库索引 Worker

若 CELERY_BEAT_SCHEDULE 已配置，可在 settings 中追加：
    'run-knowledge-worker': {
        'task': 'apps.ai.tasks.run_knowledge_index_once',
        'schedule': 60.0,  # 每 60 秒触发一次
    }

若 Celery Beat 未启用，本文件仅作占位，不影响进程启动。
"""

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=0, ignore_result=True)
def run_knowledge_index_once(self):
    """幂等地执行一次知识索引 Worker（处理单条 pending job）。

    异常被捕获后记录日志而不重试，保证 Beat 调度不中断。
    """
    try:
        import socket
        from apps.ai.services.knowledge_ingestion import KnowledgeIndexWorker
        worker_id = f'{socket.gethostname()}-celery'
        worker = KnowledgeIndexWorker()
        job = worker.run_once(worker_id)
        if job:
            logger.info(f'[knowledge_index] job={job.pk} status={job.status}')
    except Exception as exc:
        logger.error(f'[knowledge_index] run_once 执行失败: {exc}', exc_info=True)
