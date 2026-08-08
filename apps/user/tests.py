from io import StringIO

from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext


class PermissionInitializationPerformanceTests(TestCase):
    def test_idempotent_permission_initialization_uses_bounded_queries(self):
        with CaptureQueriesContext(connection) as queries:
            call_command('init_permissions', verbosity=0, stdout=StringIO())

        self.assertLessEqual(len(queries), 20)

