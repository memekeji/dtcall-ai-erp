"""
WSGI config for dtcall project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""
import os
from django.core.wsgi import get_wsgi_application

from dtcall.startup_tasks import start_project_risk_scheduler_subprocess

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dtcall.settings')

application = get_wsgi_application()

from apps.system.database_setup import initialize_database_on_startup

initialize_database_on_startup(web_entrypoint=True)
start_project_risk_scheduler_subprocess(context='wsgi')

from django.conf import settings
from apps.system.update_center_service import get_current_commit, get_current_version

# Disk may have been replaced while old workers are still serving requests.
settings.DTCALL_WSGI_RELEASE_IDENTITY = (get_current_version(), get_current_commit())

from apps.system.deployment import start_sync_worker

start_sync_worker()
