import importlib.util
import os
import shutil
import subprocess
import sys
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlparse

import yaml
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, TestCase
from django.urls import NoReverseMatch, get_resolver, reverse

from dtcall.celery import app as celery_app


BASE_DIR = Path(__file__).resolve().parent.parent


class InfrastructureContractTests(SimpleTestCase):
    def test_gunicorn_database_preflight_blocks_start_on_failure(self):
        from dtcall import gunicorn_hooks

        config_path = BASE_DIR / 'gunicorn.conf.py'
        spec = spec_from_file_location('dtcall_gunicorn_config', config_path)
        config = module_from_spec(spec)
        spec.loader.exec_module(config)
        self.assertIs(config.on_reload, config.on_starting)
        server = SimpleNamespace(log=Mock(), cfg=SimpleNamespace(uid=1000, gid=1000, initgroups=False))
        failure = subprocess.CalledProcessError(1, 'prepare_database')
        with patch.object(gunicorn_hooks.os, 'geteuid', return_value=0, create=True), \
                patch.object(gunicorn_hooks.subprocess, 'run', side_effect=failure) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                config.on_starting(server)
        run.assert_called_once_with(
            [sys.executable, str(BASE_DIR / 'manage.py'), 'prepare_database', '--startup'],
            cwd=BASE_DIR, check=True, user=1000, group=1000, extra_groups=[],
        )

    def read_project_file(self, relative_path):
        path = BASE_DIR / relative_path
        self.assertTrue(path.is_file(), f'{relative_path} must exist')
        return path.read_text(encoding='utf-8')

    def load_yaml(self, relative_path):
        return yaml.safe_load(self.read_project_file(relative_path))

    def test_ci_runs_django_checks_migration_check_and_tests(self):
        workflow = self.load_yaml('.github/workflows/ci.yml')
        commands = '\n'.join(
            step.get('run', '')
            for job in workflow['jobs'].values()
            for step in job.get('steps', [])
        )

        self.assertIn('python manage.py check', commands)
        self.assertIn('python manage.py makemigrations --check --dry-run', commands)
        self.assertIn('python manage.py test dtcall.tests -v 2', commands)
        self.assertIn('python manage.py test -v 2', commands)
        self.assertIn('docker compose config --quiet', commands)
        self.assertIn('docker-entrypoint.sh', commands)
        self.assertIn('DJANGO_SECRET_KEY', workflow['jobs']['test-and-audit']['env'])

        postgres_job = workflow['jobs']['crm-postgresql-model-tests']
        self.assertIn('postgres', postgres_job['services'])
        postgres_commands = '\n'.join(
            step.get('run', '') for step in postgres_job.get('steps', [])
        )
        self.assertIn(
            'python manage.py test apps.crm.tests.test_models -v 2',
            postgres_commands,
        )
        self.assertEqual(postgres_job['env']['DATABASE_ENGINE'], 'postgresql')
        self.assertEqual(postgres_job['env']['DATABASE_HOST'], '127.0.0.1')

    def test_dockerignore_excludes_secrets_runtime_data_and_worktree_noise(self):
        patterns = {
            line.strip()
            for line in self.read_project_file('.dockerignore').splitlines()
            if line.strip() and not line.lstrip().startswith('#')
        }

        required_patterns = {
            '.env',
            '.env.*',
            '.git',
            '.gitignore',
            '*.sqlite3',
            'media/',
            'logs/',
            '.playwright-cli/',
            '.worktrees/',
            'worktrees/',
            '__pycache__/',
            '*.py[cod]',
            '.pytest_cache/',
            '.mypy_cache/',
        }
        self.assertTrue(required_patterns.issubset(patterns))

    def test_entrypoint_prepares_database_before_default_multi_worker_asgi_start(self):
        entrypoint = self.read_project_file('docker-entrypoint.sh')

        self.assertIn('if [ "$#" -gt 0 ]; then', entrypoint)
        self.assertIn('exec "$@"', entrypoint)
        self.assertIn('exec gunicorn', entrypoint)
        self.assertIn('uvicorn.workers.UvicornWorker', entrypoint)
        self.assertIn('GUNICORN_WORKERS:-4', entrypoint)
        self.assertIn('dtcall.asgi:application', entrypoint)
        self.assertNotIn('manage.py migrate', entrypoint)
        self.assertLess(entrypoint.index('manage.py prepare_database --startup'), entrypoint.index('exec gunicorn'))
        self.assertNotIn('||', entrypoint)
        self.assertLess(entrypoint.index('exec "$@"'), entrypoint.index('exec gunicorn'))

        shell = shutil.which('sh')
        if shell is None:
            self.skipTest('当前 Windows 环境没有 sh，无法执行 entrypoint')

        entrypoint_path = BASE_DIR / 'docker-entrypoint.sh'
        success = subprocess.run(
            [shell, str(entrypoint_path), sys.executable, '-c', 'pass'],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(success.returncode, 0)

        failure = subprocess.run(
            [shell, str(entrypoint_path), sys.executable, '-c', 'raise SystemExit(23)'],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(failure.returncode, 23)

    def test_default_logging_does_not_write_every_sql_statement(self):
        self.assertEqual(
            settings.LOGGING['loggers']['django.db.backends']['level'],
            'WARNING',
        )

    def test_asgi_server_dependencies_support_multi_worker_websockets(self):
        requirements = self.read_project_file('requirements.txt').splitlines()

        self.assertIn('gunicorn==21.2.0', requirements)
        self.assertIn('uvicorn[standard]==0.30.1', requirements)

    def test_runtime_dependencies_are_pinned(self):
        requirements = self.read_project_file('requirements.txt').splitlines()

        self.assertIn('celery==5.4.0', requirements)
        self.assertIn('django-celery-beat==2.9.0', requirements)
        self.assertIn('daphne==4.1.2', requirements)

    def test_celery_application_is_defined_and_exported(self):
        celery_module = self.read_project_file('dtcall/celery.py')
        package_init = self.read_project_file('dtcall/__init__.py')

        self.assertIn("Celery('dtcall')", celery_module)
        self.assertIn("config_from_object('django.conf:settings', namespace='CELERY')", celery_module)
        self.assertIn('autodiscover_tasks()', celery_module)
        self.assertIn('from .celery import app as celery_app', package_init)
        self.assertIn("__all__ = ('celery_app',)", package_init)
        self.assertIn("'django_celery_beat'", self.read_project_file('dtcall/settings.py'))

    def test_package_import_continues_when_celery_is_not_installed(self):
        package_path = BASE_DIR / 'dtcall' / '__init__.py'
        package_name = 'dtcall_without_celery_for_test'
        spec = spec_from_file_location(
            package_name,
            package_path,
            submodule_search_locations=[str(package_path.parent)],
        )
        module = module_from_spec(spec)

        with patch.dict(sys.modules, {package_name: module, 'celery': None}):
            spec.loader.exec_module(module)

        self.assertIsNone(module.celery_app)

    def test_settings_omit_celery_beat_when_celery_is_not_installed(self):
        settings_path = BASE_DIR / 'dtcall' / 'settings.py'
        spec = spec_from_file_location(
            'dtcall_settings_without_celery_for_test',
            settings_path,
        )
        module = module_from_spec(spec)
        original_find_spec = importlib.util.find_spec

        def find_spec_without_celery(name, *args, **kwargs):
            if name in {'celery', 'django_celery_beat'}:
                return None
            return original_find_spec(name, *args, **kwargs)

        with patch('importlib.util.find_spec', side_effect=find_spec_without_celery):
            spec.loader.exec_module(module)

        self.assertNotIn('django_celery_beat', module.INSTALLED_APPS)

    def test_celery_uses_redis_broker_and_result_backend(self):
        from dtcall import settings as dtcall_settings

        self.assertEqual(
            dtcall_settings._build_redis_url('redis', '6379', '', 3),
            'redis://redis:6379/3',
        )
        self.assertEqual(
            dtcall_settings._build_redis_url('redis', '6379', 'p@ss:word', 4),
            'redis://:p%40ss%3Aword@redis:6379/4',
        )
        with patch.object(dtcall_settings, 'REDIS_PASSWORD', 'p@ss:word'):
            with patch.dict(
                os.environ,
                {'CELERY_BROKER_URL': 'redis://redis:6379/3'},
                clear=False,
            ):
                self.assertEqual(
                    dtcall_settings._celery_redis_url(
                        'CELERY_BROKER_URL',
                        3,
                    ),
                    'redis://:p%40ss%3Aword@redis:6379/3',
                )

        broker_url = urlparse(settings.CELERY_BROKER_URL)
        result_backend = urlparse(settings.CELERY_RESULT_BACKEND)
        self.assertEqual(broker_url.scheme, 'redis')
        self.assertEqual(broker_url.path, '/3')
        self.assertEqual(result_backend.scheme, 'redis')
        self.assertEqual(result_backend.path, '/4')
        self.assertEqual(celery_app.conf.broker_url, settings.CELERY_BROKER_URL)
        self.assertEqual(celery_app.conf.result_backend, settings.CELERY_RESULT_BACKEND)

    def test_redis_url_preserves_scheme_username_query_and_encodes_password(self):
        from dtcall import settings as dtcall_settings

        self.assertEqual(
            dtcall_settings._build_redis_url(
                host='cache.example',
                port='6380',
                password='p@ss:word',
                database=2,
                scheme='rediss',
                username='worker',
                query='ssl_cert_reqs=required&socket_timeout=5',
            ),
            'rediss://worker:p%40ss%3Aword@cache.example:6380/2'
            '?ssl_cert_reqs=required&socket_timeout=5',
        )

    def test_redis_clients_use_structured_urls_for_cache_channels_and_celery(self):
        from dtcall import settings as dtcall_settings

        urls = dtcall_settings._redis_service_urls(
            host='cache.example',
            port='6380',
            password='p@ss:word',
            scheme='rediss',
            username='worker',
            query='ssl_cert_reqs=required',
        )
        self.assertEqual(
            urls,
            {
                'cache': 'rediss://worker:p%40ss%3Aword@cache.example:6380/1'
                '?ssl_cert_reqs=required',
                'channels': 'rediss://worker:p%40ss%3Aword@cache.example:6380/2'
                '?ssl_cert_reqs=required',
                'celery': 'rediss://worker:p%40ss%3Aword@cache.example:6380/3'
                '?ssl_cert_reqs=required',
                'results': 'rediss://worker:p%40ss%3Aword@cache.example:6380/4'
                '?ssl_cert_reqs=required',
            },
        )

        with patch.object(dtcall_settings, 'REDIS_HOST', ''):
            with patch.object(
                dtcall_settings,
                'REDIS_URL',
                'rediss://cache-user:p%40ss%3Aword@cache.example:6380/0'
                '?ssl_cert_reqs=required',
            ):
                with patch.object(dtcall_settings, 'REDIS_PASSWORD', ''):
                    parsed_urls = dtcall_settings._redis_service_urls()

        self.assertEqual(
            parsed_urls['celery'],
            'rediss://cache-user:p%40ss%3Aword@cache.example:6380/3'
            '?ssl_cert_reqs=required',
        )

    def test_redis_url_alone_enables_shared_redis_clients(self):
        from dtcall import settings as dtcall_settings

        self.assertTrue(
            dtcall_settings._redis_is_configured(
                host='',
                url='rediss://cache-user:p%40ss@cache.example:6380/0',
            )
        )
        self.assertFalse(dtcall_settings._redis_is_configured(host='', url=''))

    @patch('socket.create_connection')
    def test_redis_healthcheck_detects_available_endpoint(self, mock_create_connection):
        from dtcall import settings as dtcall_settings

        mock_socket = mock_create_connection.return_value.__enter__.return_value
        self.assertIsNotNone(mock_socket)
        self.assertTrue(
            dtcall_settings._redis_is_available(
                host='127.0.0.1',
                port='6379',
                url='',
                timeout=0.1,
            )
        )

    @patch('socket.create_connection', side_effect=OSError('connection refused'))
    def test_redis_healthcheck_returns_false_when_endpoint_is_unreachable(self, _mock_create_connection):
        from dtcall import settings as dtcall_settings

        self.assertFalse(
            dtcall_settings._redis_is_available(
                host='127.0.0.1',
                port='6379',
                url='',
                timeout=0.1,
            )
        )

    def test_session_engine_defaults_to_database_backend(self):
        self.assertEqual(
            settings.SESSION_ENGINE,
            'django.contrib.sessions.backends.db',
        )

    def test_message_test_urlconf_is_importable_and_routes_messages(self):
        urlconf = import_module('apps.message.test_urls')
        self.assertTrue(urlconf.urlpatterns)
        match = get_resolver(urlconf).resolve('/message/messages/')
        self.assertEqual(match.url_name, 'message-list')

    def test_compose_has_private_healthy_data_services_and_app_processes(self):
        compose = self.load_yaml('docker-compose.yml')
        services = compose['services']

        for service_name in ('db', 'redis'):
            self.assertNotIn('ports', services[service_name])
            self.assertIn('healthcheck', services[service_name])

        self.assertEqual(
            services['redis']['command'],
            ['sh', '-c', 'exec redis-server --requirepass "$${REDIS_PASSWORD}"'],
        )

        for service_name in ('migration', 'worker', 'beat'):
            environment = services[service_name]['environment']
            self.assertEqual(
                environment['CELERY_BROKER_URL'],
                '${CELERY_BROKER_URL:-redis://redis:6379/3}',
            )
            self.assertEqual(
                environment['CELERY_RESULT_BACKEND'],
                '${CELERY_RESULT_BACKEND:-redis://redis:6379/4}',
            )

        for service_name in (
            'migration',
            'web',
            'worker',
            'beat',
            'ai-orchestrator',
            'project-risk-refresh',
        ):
            self.assertIn(service_name, services)

        self.assertEqual(
            services['migration']['command'],
            ['python', 'manage.py', 'prepare_database', '--startup'],
        )
        self.assertEqual(services['migration']['restart'], 'no')

        migration_dependencies = services['migration']['depends_on']
        self.assertEqual(
            migration_dependencies['db']['condition'],
            'service_healthy',
        )
        self.assertNotIn('redis', migration_dependencies)

        for service_name in ('web', 'worker', 'beat'):
            dependencies = services[service_name]['depends_on']
            self.assertEqual(dependencies['db']['condition'], 'service_healthy')
            self.assertEqual(dependencies['redis']['condition'], 'service_healthy')

        for service_name in ('web', 'worker', 'beat'):
            dependencies = services[service_name]['depends_on']
            self.assertEqual(
                dependencies['migration']['condition'],
                'service_completed_successfully',
            )

        self.assertEqual(
            services['worker']['command'],
            ['celery', '-A', 'dtcall', 'worker', '--loglevel=INFO'],
        )
        self.assertEqual(
            services['beat']['command'],
            [
                'celery',
                '-A',
                'dtcall',
                'beat',
                '--loglevel=INFO',
                '--scheduler',
                'django_celery_beat.schedulers:DatabaseScheduler',
            ],
        )
        self.assertEqual(
            services['ai-orchestrator']['command'],
            ['python', 'manage.py', 'run_ai_orchestrator'],
        )
        self.assertEqual(
            services['project-risk-refresh']['command'],
            [
                'python',
                'manage.py',
                'run_project_risk_refresh_scheduler',
                '--hour',
                '12',
                '--minute',
                '0',
            ],
        )

    def test_static_collection_is_one_shot_and_shared_with_web(self):
        compose = self.load_yaml('docker-compose.yml')
        services = compose['services']

        self.assertEqual(
            services['collectstatic']['command'],
            ['python', 'manage.py', 'collectstatic', '--noinput'],
        )
        self.assertEqual(services['collectstatic']['restart'], 'no')
        self.assertIn('staticfiles:/app/staticfiles', services['collectstatic']['volumes'])
        self.assertIn('staticfiles:/app/staticfiles', services['web']['volumes'])
        self.assertEqual(
            services['collectstatic']['depends_on']['migration']['condition'],
            'service_completed_successfully',
        )
        for service_name in ('web', 'worker', 'beat'):
            self.assertEqual(
                services[service_name]['depends_on']['collectstatic']['condition'],
                'service_completed_successfully',
            )
        self.assertIn('staticfiles', compose['volumes'])

    def test_onlyoffice_profile_and_secret_are_optional_when_disabled(self):
        compose = self.load_yaml('docker-compose.yml')
        services = compose['services']

        self.assertNotIn('onlyoffice', services)
        self.assertEqual(
            services['web']['environment']['ONLYOFFICE_ENABLED'],
            '${ONLYOFFICE_ENABLED:-false}',
        )
        self.assertEqual(
            services['web']['environment']['ONLYOFFICE_JWT_SECRET'],
            '${ONLYOFFICE_JWT_SECRET:-}',
        )

        from dtcall import settings as dtcall_settings

        self.assertEqual(dtcall_settings._resolve_onlyoffice_jwt_secret(False, ''), '')
        with self.assertRaises(ImproperlyConfigured):
            dtcall_settings._resolve_onlyoffice_jwt_secret(True, '')

    def test_onlyoffice_override_closes_enabled_web_configuration(self):
        override = self.load_yaml('docker-compose.onlyoffice.yml')
        services = override['services']

        self.assertIn('onlyoffice', services)
        self.assertEqual(
            services['web']['environment']['ONLYOFFICE_ENABLED'],
            'true',
        )
        self.assertIn(
            '${ONLYOFFICE_JWT_SECRET:?',
            services['web']['environment']['ONLYOFFICE_JWT_SECRET'],
        )
        self.assertIn(
            '${ONLYOFFICE_JWT_SECRET:?',
            services['onlyoffice']['environment']['JWT_SECRET'],
        )
        self.assertEqual(
            services['web']['environment']['ONLYOFFICE_JWT_SECRET'],
            services['onlyoffice']['environment']['JWT_SECRET'],
        )
        self.assertEqual(
            services['web']['environment']['ONLYOFFICE_SERVER_URL'],
            '${ONLYOFFICE_SERVER_URL:-http://onlyoffice}',
        )
        self.assertEqual(
            services['onlyoffice']['ports'][0].split(':', 1)[0],
            '127.0.0.1',
        )
        self.assertEqual(
            services['onlyoffice']['healthcheck']['test'],
            ['CMD-SHELL', 'curl -fsS http://localhost/healthcheck >/dev/null'],
        )
        self.assertEqual(
            services['web']['depends_on']['onlyoffice']['condition'],
            'service_healthy',
        )

    def test_ci_runs_real_docker_smoke_and_docs_define_compose_modes(self):
        workflow = self.load_yaml('.github/workflows/ci.yml')
        commands = '\n'.join(
            step.get('run', '')
            for job in workflow['jobs'].values()
            for step in job.get('steps', [])
        )
        self.assertIn('scripts/ci/docker_smoke.sh', commands)
        self.assertIn(
            'docker compose -f docker-compose.yml '
            '-f docker-compose.onlyoffice.yml config --quiet',
            commands,
        )
        override_config_step = next(
            step
            for step in workflow['jobs']['test-and-audit']['steps']
            if 'docker-compose.onlyoffice.yml' in step.get('run', '')
        )
        self.assertEqual(
            override_config_step['env']['ONLYOFFICE_JWT_SECRET'],
            'ci-onlyoffice-jwt-secret',
        )

        smoke = self.read_project_file('scripts/ci/docker_smoke.sh')
        self.assertIn('trap cleanup EXIT', smoke)
        self.assertIn('docker build', smoke)
        self.assertIn('docker image inspect', smoke)
        self.assertIn('collectstatic', smoke)
        self.assertIn('docker compose', smoke)
        self.assertIn('docker top', smoke)
        self.assertIn('DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1', smoke)
        self.assertGreaterEqual(
            smoke.count('--env SECURE_SSL_REDIRECT=False'),
            2,
        )
        self.assertIn('STATIC_VOLUME', smoke)
        self.assertIn('docker volume create', smoke)
        self.assertIn(
            'source="$STATIC_VOLUME",target=/app/staticfiles',
            smoke,
        )
        self.assertIn("--write-out '%{http_code}'", smoke)
        self.assertIn('/static/img/favicon.ico', smoke)
        self.assertIn("http_status", smoke)
        self.assertGreaterEqual(
            smoke.count('--env DJANGO_SECRET_KEY="$DJANGO_SECRET_KEY"'),
            2,
        )
        self.assertNotIn('docker compose -p "$PROJECT_NAME" -f "$ROOT_DIR/docker-compose.yml" run', smoke)
        self.assertIn('DATABASE_ENGINE=postgresql', smoke)
        self.assertIn('DATABASE_HOST=invalid-db-host', smoke)
        self.assertIn('DATABASE_CONNECT_TIMEOUT=1', smoke)
        self.assertIn('python manage.py migrate --noinput', smoke)

        docs = self.read_project_file('docs/deployment/docker-compose.md')
        self.assertIn('docker compose up -d', docs)
        self.assertIn(
            'docker compose -f docker-compose.yml -f docker-compose.onlyoffice.yml up -d',
            docs,
        )
        env_example = self.read_project_file('.env.example')
        self.assertIn(
            'docker compose -f docker-compose.yml -f docker-compose.onlyoffice.yml up -d',
            env_example,
        )

    def test_whitenoise_and_celery_timezone_are_configured(self):
        self.assertIn(
            'whitenoise.middleware.WhiteNoiseMiddleware',
            settings.MIDDLEWARE,
        )
        self.assertEqual(
            settings.STORAGES['staticfiles']['BACKEND'],
            'whitenoise.storage.CompressedManifestStaticFilesStorage',
        )
        self.assertEqual(settings.CELERY_TIMEZONE, settings.TIME_ZONE)
        self.assertEqual(settings.CELERY_TIMEZONE, 'Asia/Shanghai')
        self.assertFalse(settings.CELERY_ENABLE_UTC)

    def test_dockerfile_uses_non_privileged_writable_app_user(self):
        dockerfile = self.read_project_file('Dockerfile')

        self.assertIn('useradd', dockerfile)
        self.assertIn('USER dtcall', dockerfile)
        self.assertIn('chown -R dtcall:dtcall /app', dockerfile)
        self.assertIn('mkdir -p /app/media /app/staticfiles', dockerfile)

    def test_migration_failure_blocks_runtime_services(self):
        services = self.load_yaml('docker-compose.yml')['services']

        self.assertEqual(services['migration']['restart'], 'no')
        for service_name in ('web', 'worker', 'beat'):
            self.assertEqual(
                services[service_name]['depends_on']['migration']['condition'],
                'service_completed_successfully',
            )

    def test_dockerfile_installs_postgresql_client(self):
        dockerfile = self.read_project_file('Dockerfile')

        self.assertIn('postgresql-client', dockerfile)


class DatabaseConfigurationTests(SimpleTestCase):
    def test_missing_secret_key_is_generated_and_persisted_for_first_startup(self):
        from tempfile import TemporaryDirectory
        from dtcall import settings as dtcall_settings

        with TemporaryDirectory() as directory:
            env_path = Path(directory) / '.env'
            env_path.write_text('DEBUG=False\nDJANGO_SECRET_KEY=\n', encoding='utf-8')

            with patch.dict(os.environ, {'DJANGO_SECRET_KEY': ''}, clear=False):
                generated = dtcall_settings._ensure_secret_key(env_path)
                self.assertGreaterEqual(len(generated), 32)
                self.assertEqual(os.environ['DJANGO_SECRET_KEY'], generated)
                self.assertIn(
                    f'DJANGO_SECRET_KEY={generated}',
                    env_path.read_text(encoding='utf-8'),
                )

                os.environ['DJANGO_SECRET_KEY'] = ''
                second = dtcall_settings._ensure_secret_key(env_path)
                self.assertEqual(second, generated)

    def test_env_file_parser_accepts_shell_export_assignment(self):
        from dtcall import settings as dtcall_settings

        self.assertEqual(
            dtcall_settings._parse_env_assignment(
                'export DJANGO_SECRET_KEY="production-secret"'
            ),
            ('DJANGO_SECRET_KEY', 'production-secret'),
        )

    def test_missing_secret_key_is_rejected_outside_testing(self):
        from dtcall import settings as dtcall_settings

        with self.assertRaises(ImproperlyConfigured):
            dtcall_settings._resolve_secret_key('')

    def test_missing_database_environment_uses_dummy_backend(self):
        from dtcall import settings as dtcall_settings

        keys = [
            'DATABASE_URL',
            'DATABASE_ENGINE',
            'DATABASE_TYPE',
            'DB_ENGINE',
            'DATABASE_HOST',
            'DATABASE_NAME',
        ]
        saved = {key: os.environ.get(key) for key in keys}
        try:
            for key in keys:
                os.environ.pop(key, None)

            with patch.object(dtcall_settings.sys, 'argv', ['manage.py', 'runserver']):
                database_config = dtcall_settings._database_from_env()
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        self.assertEqual(
            database_config['ENGINE'],
            'django.db.backends.dummy',
        )

    def test_mysql_database_options_ignore_legacy_init_command(self):
        from dtcall import settings as dtcall_settings

        with patch.dict(os.environ, {'MYSQL_INIT_COMMAND': "'STRICT_TRANS_TABLES'"}):
            options = dtcall_settings._database_options('django.db.backends.mysql')

        self.assertNotIn('init_command', options)

    def test_mysql_database_options_ignore_full_legacy_init_command(self):
        from dtcall import settings as dtcall_settings

        with patch.dict(
            os.environ,
            {'MYSQL_INIT_COMMAND': "SET SESSION sql_mode='STRICT_TRANS_TABLES,NO_ZERO_DATE'"},
        ):
            options = dtcall_settings._database_options('django.db.backends.mysql')

        self.assertNotIn('init_command', options)

    def test_mysql_database_options_ignore_malformed_legacy_init_command(self):
        from dtcall import settings as dtcall_settings

        with patch.dict(
            os.environ,
            {'MYSQL_INIT_COMMAND': "SET sql_mode=''STRICT_TRANS_TABLES'';"},
        ):
            options = dtcall_settings._database_options('django.db.backends.mysql')

        self.assertNotIn('init_command', options)

    def test_mysql_database_options_ignore_malformed_session_init_command(self):
        from dtcall import settings as dtcall_settings

        with patch.dict(
            os.environ,
            {'MYSQL_INIT_COMMAND': "SET SESSION sql_mode=''STRICT_TRANS_TABLES,NO_ZERO_DATE'';"},
        ):
            options = dtcall_settings._database_options('django.db.backends.mysql')

        self.assertNotIn('init_command', options)

    def test_mysql_database_options_ignore_double_quoted_init_command(self):
        from dtcall import settings as dtcall_settings

        with patch.dict(os.environ, {'MYSQL_INIT_COMMAND': "''STRICT_TRANS_TABLES'';"}):
            options = dtcall_settings._database_options('django.db.backends.mysql')

        self.assertNotIn('init_command', options)

    def test_database_url_ignores_mysql_init_command_query_param(self):
        from dtcall import settings as dtcall_settings

        config = dtcall_settings._database_from_url(
            "mysql://root:secret@127.0.0.1:3306/dtcall?init_command=%27STRICT_TRANS_TABLES%27"
        )

        self.assertNotIn('init_command', config['OPTIONS'])

    def test_database_setup_build_config_ignores_mysql_init_command(self):
        from apps.system.database_setup import build_database_config

        config = build_database_config({
            'DATABASE_ENGINE': 'mysql',
            'DATABASE_HOST': '127.0.0.1',
            'DATABASE_PORT': '3306',
            'DATABASE_NAME': 'dtcall',
            'DATABASE_USER': 'root',
            'DATABASE_PASSWORD': 'secret',
            'MYSQL_INIT_COMMAND': 'STRICT_TRANS_TABLES',
        })

        self.assertNotIn('init_command', config['OPTIONS'])

    def test_runserver_auto_starts_project_risk_scheduler_subprocess(self):
        from dtcall import startup_tasks

        with patch.dict(
            os.environ,
            {'AUTO_START_PROJECT_RISK_REFRESH_SCHEDULER': 'true'},
            clear=False,
        ):
            os.environ.pop('DTCALL_PROJECT_RISK_SCHEDULER_STARTED', None)
            os.environ.pop('DTCALL_PROJECT_RISK_SCHEDULER_CHILD', None)
            with patch.object(startup_tasks.sys, 'argv', ['manage.py', 'runserver']):
                with patch('dtcall.startup_tasks.subprocess.Popen') as popen:
                    started = startup_tasks.start_project_risk_scheduler_subprocess(
                        context='runserver'
                    )

        self.assertTrue(started)
        popen.assert_called_once()

    def test_non_runserver_command_does_not_auto_start_project_risk_scheduler(self):
        from dtcall import startup_tasks

        with patch.dict(
            os.environ,
            {'AUTO_START_PROJECT_RISK_REFRESH_SCHEDULER': 'true'},
            clear=False,
        ):
            os.environ.pop('DTCALL_PROJECT_RISK_SCHEDULER_STARTED', None)
            os.environ.pop('DTCALL_PROJECT_RISK_SCHEDULER_CHILD', None)
            with patch.object(startup_tasks.sys, 'argv', ['manage.py', 'migrate']):
                with patch('dtcall.startup_tasks.subprocess.Popen') as popen:
                    started = startup_tasks.start_project_risk_scheduler_subprocess(
                        context='runserver'
                    )

        self.assertFalse(started)
        popen.assert_not_called()

    def test_wsgi_does_not_auto_start_project_risk_scheduler_by_default(self):
        from dtcall import startup_tasks

        with patch.dict(
            os.environ,
            {'AUTO_START_PROJECT_RISK_REFRESH_SCHEDULER': 'true'},
            clear=False,
        ):
            os.environ.pop('DTCALL_PROJECT_RISK_SCHEDULER_STARTED', None)
            os.environ.pop('DTCALL_PROJECT_RISK_SCHEDULER_CHILD', None)
            with patch.object(startup_tasks.sys, 'argv', ['gunicorn', 'dtcall.wsgi:application']):
                with patch('dtcall.startup_tasks.subprocess.Popen') as popen:
                    started = startup_tasks.start_project_risk_scheduler_subprocess(
                        context='wsgi'
                    )

        self.assertFalse(started)
        popen.assert_not_called()


class ProjectSmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        get_user_model().objects.create_superuser(
            username='project_smoke_admin',
            password='test-pass-123',
        )
        from apps.system.database_setup import _clear_state_cache

        _clear_state_cache()

    def test_root_redirects_to_login(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/user/login/')

    def test_root_redirects_to_login_for_authenticated_user_without_permissions(self):
        user = get_user_model().objects.create_user(
            username='project_smoke_no_permission',
            password='test-pass-123',
        )
        self.client.force_login(user)

        response = self.client.get('/')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/user/login/')

    def test_logout_is_available_to_authenticated_user_without_permissions(self):
        user = get_user_model().objects.create_user(
            username='project_smoke_logout_no_permission',
            password='test-pass-123',
        )
        for path in ('/logout/', '/user/logout/'):
            with self.subTest(path=path):
                self.client.force_login(user)
                session = self.client.session
                session['admin_id'] = user.id
                session.save()

                response = self.client.get(path)

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response['Location'], '/user/login/')
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertNotIn('admin_id', self.client.session)

    def test_business_page_still_requires_permissions(self):
        user = get_user_model().objects.create_user(
            username='project_smoke_denied',
            password='test-pass-123',
        )
        self.client.force_login(user)

        response = self.client.get('/user/employee/')

        self.assertEqual(response.status_code, 403)

    def test_login_page_is_accessible(self):
        response = self.client.get(reverse('user:login'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '企业数字化管理平台')

    def test_core_named_routes_resolve(self):
        route_names = [
            'user:login',
            'home:main',
            'home:dashboard',
            'finance:finance_index',
            'finance:expense_list',
            'customer:customer_list',
            'production:baseinfo_index',
            'production:procedure_list',
            'project:project_list',
            'project:project_category_list',
            'disk:index',
            'ai:chat',
            'ai:workflow_list',
        ]

        unresolved = []
        for route_name in route_names:
            try:
                reverse(route_name)
            except NoReverseMatch:
                unresolved.append(route_name)

        self.assertEqual(unresolved, [])

    def test_core_module_entrypoints_do_not_error_for_anonymous_users(self):
        paths = [
            reverse('finance:finance_index'),
            reverse('finance:expense_list'),
            reverse('customer:customer_list'),
            reverse('production:baseinfo_index'),
            reverse('production:procedure_list'),
            reverse('project:project_list'),
            reverse('project:project_category_list'),
            reverse('disk:index'),
            reverse('ai:chat'),
            reverse('ai:workflow_list'),
        ]

        failures = []
        for path in paths:
            response = self.client.get(path)
            if response.status_code >= 500:
                failures.append((path, response.status_code))

        self.assertEqual(failures, [])

    def test_static_media_and_temp_urls_are_configured(self):
        self.assertEqual(settings.STATIC_URL, '/static/')
        self.assertEqual(settings.MEDIA_URL, '/media/')
        self.assertEqual(settings.TEMP_URL, '/temp/')
