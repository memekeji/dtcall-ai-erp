"""
WSGI config for dtcall project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dtcall.settings')

application = get_wsgi_application()

# 启动副作用守卫：测试/并发多进程环境可设 DJANGO_RUN_STARTUP_TASKS=0 跳过。
# 生产部署建议将数据库初始化移至容器 entrypoint，而非 WSGI import 期间执行。
if os.environ.get('DJANGO_RUN_STARTUP_TASKS', '1') == '1':
    from apps.system.database_setup import initialize_database_on_startup

    initialize_database_on_startup(web_entrypoint=True)
# start_project_risk_scheduler_subprocess 已移除：由 Celery beat 调度 (AUTO_START_LEGACY_WORKERS=false)

from django.conf import settings
from apps.system.update_center_service import get_current_commit, get_current_version

# Disk may have been replaced while old workers are still serving requests.
settings.DTCALL_WSGI_RELEASE_IDENTITY = (get_current_version(), get_current_commit())

if os.environ.get('DJANGO_RUN_STARTUP_TASKS', '1') == '1':
    from apps.system.deployment import start_sync_worker

    start_sync_worker()
