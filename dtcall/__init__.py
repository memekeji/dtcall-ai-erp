try:
    from .celery import app as celery_app
except ModuleNotFoundError as exc:
    if exc.name != 'celery':
        raise
    # Keep the web process available when the optional worker dependency is absent.
    celery_app = None

import pymysql

pymysql.install_as_MySQLdb()

__all__ = ('celery_app',)
