"""
ASGI config for dtcall project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dtcall.settings')

django_asgi_app = get_asgi_application()

# 启动副作用守卫：测试/并发多进程环境可设 DJANGO_RUN_STARTUP_TASKS=0 跳过。
# 生产部署建议将数据库初始化与后台 worker 启动移至容器 entrypoint，
# 而不是在 ASGI 入口 import 期间执行。
if os.environ.get('DJANGO_RUN_STARTUP_TASKS', '1') == '1':
    from apps.system.database_setup import initialize_database_on_startup

    initialize_database_on_startup(web_entrypoint=True)

    from apps.system.deployment import start_sync_worker

    start_sync_worker()

from apps.message.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter({
    'http': django_asgi_app,
    'websocket': AuthMiddlewareStack(
        URLRouter(websocket_urlpatterns)
    ),
})
