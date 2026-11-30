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

start_project_risk_scheduler_subprocess(context='wsgi')

application = get_wsgi_application()

from apps.system.database_setup import initialize_database_on_startup

initialize_database_on_startup()

from apps.system.deployment import start_sync_worker

start_sync_worker()
