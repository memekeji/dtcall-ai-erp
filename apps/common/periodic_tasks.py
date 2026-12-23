"""
Celery 定期任务 — 收敛原 startup_tasks.py 中三个独立子进程 Worker

每个任务是对应管理命令的 Celery 包装（单次迭代入口），
通过 CELERY_BEAT_SCHEDULE（settings.py）调度，取代 detached 子进程模式。
"""

import logging

from celery import shared_task

logger = logging.getLogger('apps')


@shared_task(name='apps.common.periodic_tasks.run_acquisition_worker_once', bind=True)
def run_acquisition_worker_once(self):
    """执行一次客户采集 Worker 迭代（对应 run_acquisition_worker --once）。"""
    try:
        import socket
        import os
        from apps.spider.services.orchestrator import AcquisitionWorker
        worker_id = f'celery-{socket.gethostname()}-{os.getpid()}'
        worker = AcquisitionWorker(worker_id=worker_id)
        try:
            result = worker.run_once()
            if result:
                logger.info('[periodic_tasks] acquisition_worker: 处理了一条采集任务')
            else:
                logger.debug('[periodic_tasks] acquisition_worker: 队列为空，跳过')
        finally:
            worker.close()
    except Exception as exc:
        logger.warning('[periodic_tasks] acquisition_worker 异常: %s', exc, exc_info=True)


@shared_task(name='apps.common.periodic_tasks.run_project_risk_refresh_once', bind=True)
def run_project_risk_refresh_once(self):
    """执行一次项目风险分析刷新（对应 refresh_project_risk_analyses 命令）。"""
    try:
        from django.core.management import call_command
        call_command('refresh_project_risk_analyses', verbosity=0)
        logger.info('[periodic_tasks] project_risk_refresh: 刷新完成')
    except Exception as exc:
        logger.warning('[periodic_tasks] project_risk_refresh 异常: %s', exc, exc_info=True)


@shared_task(name='apps.common.periodic_tasks.run_knowledge_worker_once', bind=True)
def run_knowledge_worker_once(self):
    """执行一次知识库索引 Worker 迭代（对应 run_knowledge_worker --once）。"""
    try:
        import socket
        import os
        from apps.ai.services.knowledge_ingestion import KnowledgeIndexWorker
        worker_id = f'celery-{socket.gethostname()}-{os.getpid()}-knowledge'
        worker = KnowledgeIndexWorker()
        job = worker.run_once(worker_id)
        if job:
            logger.info('[periodic_tasks] knowledge_worker: job=%s status=%s', job.pk, job.status)
        else:
            logger.debug('[periodic_tasks] knowledge_worker: 队列为空，跳过')
    except Exception as exc:
        logger.warning('[periodic_tasks] knowledge_worker 异常: %s', exc, exc_info=True)
