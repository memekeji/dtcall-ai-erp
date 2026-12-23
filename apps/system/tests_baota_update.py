import json
import tempfile
import os
import sqlite3
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

from django.test import RequestFactory, SimpleTestCase, override_settings


class BaotaUpdateTests(SimpleTestCase):
    def test_dependency_installer_uses_project_python_and_domestic_https_index(self):
        from apps.system import baota_update

        with tempfile.TemporaryDirectory() as directory:
            with patch.object(baota_update, 'BASE_DIR', Path(directory)), \
                 patch('apps.system.baota_update.subprocess.run') as run:
                run.return_value = Mock(returncode=0, stdout='', stderr='')
                baota_update.install_baota_requirements(Path('/stage/requirements.txt'))

        # bootstrap call is first; install call is second
        self.assertGreaterEqual(run.call_count, 2)
        # check bootstrap call uses aliyun index-url and upgrades pip/setuptools/wheel
        bootstrap_args = run.call_args_list[0][0][0]
        self.assertEqual(bootstrap_args[:3], [sys.executable, '-m', 'pip'])
        bootstrap_index = bootstrap_args[bootstrap_args.index('--index-url') + 1]
        self.assertTrue(bootstrap_index.startswith('https://'))
        self.assertIn('aliyun.com', bootstrap_index)
        self.assertIn('--upgrade', bootstrap_args)
        self.assertIn('pip', bootstrap_args)
        self.assertIn('setuptools', bootstrap_args)
        self.assertIn('wheel', bootstrap_args)
        # check main install call
        args, kwargs = run.call_args_list[1]
        self.assertEqual(args[0][:3], [sys.executable, '-m', 'pip'])
        self.assertIn('--no-input', args[0])
        index = args[0][args[0].index('--index-url') + 1]
        self.assertTrue(index.startswith('https://'))
        self.assertIn('aliyun.com', index)
        self.assertIn('--prefer-binary', args[0])
        self.assertEqual(args[0][-2:], ['-r', str(Path('/stage/requirements.txt'))])
        self.assertTrue(kwargs['check'])
        self.assertGreaterEqual(kwargs['timeout'], 600)

    def test_dependency_installer_retries_on_first_failure_and_succeeds(self):
        """bootstrap + main-install-fail + retry-success = 3 subprocess.run calls."""
        from apps.system import baota_update

        call_number = []

        def run_side_effect(command, **kwargs):
            call_number.append(command)
            # second call is the first main install – make it fail
            if len(call_number) == 2:
                exc = subprocess.CalledProcessError(1, command, stderr='No matching distribution found for oss2==2.18.5')
                exc.stdout = ''
                exc.stderr = 'No matching distribution found for oss2==2.18.5'
                raise exc
            return Mock(returncode=0, stdout='', stderr='')

        with tempfile.TemporaryDirectory() as directory:
            with patch.object(baota_update, 'BASE_DIR', Path(directory)), \
                 patch('apps.system.baota_update.subprocess.run', side_effect=run_side_effect):
                # should NOT raise – retry (3rd call) succeeds
                baota_update.install_baota_requirements(Path('/stage/requirements.txt'))

        self.assertEqual(len(call_number), 3)
        # call order: bootstrap, main-install, retry-install
        self.assertIn('--upgrade', call_number[0])
        self.assertIn('--prefer-binary', call_number[1])
        self.assertIn('--prefer-binary', call_number[2])
        self.assertEqual(call_number[1][-2:], ['-r', str(Path('/stage/requirements.txt'))])
        self.assertEqual(call_number[2][-2:], ['-r', str(Path('/stage/requirements.txt'))])

    def test_dependency_installer_raises_with_log_path_and_stderr_on_total_failure(self):
        """Both main-install and retry fail: ValueError must include log path and stderr tail."""
        from apps.system import baota_update

        call_number = []
        stderr_text = 'No matching distribution found for oss2==2.18.5'

        def run_side_effect(command, **kwargs):
            call_number.append(command)
            if len(call_number) >= 2:
                exc = subprocess.CalledProcessError(1, command)
                exc.stdout = ''
                exc.stderr = stderr_text
                raise exc
            return Mock(returncode=0, stdout='', stderr='')

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            with patch.object(baota_update, 'BASE_DIR', base), \
                 patch('apps.system.baota_update.subprocess.run', side_effect=run_side_effect):
                with self.assertRaises(ValueError) as ctx:
                    baota_update.install_baota_requirements(Path('/stage/requirements.txt'))

                message = str(ctx.exception)
                # message must contain a pip log file path and the stderr tail
                self.assertIn('pip-', message)
                self.assertIn('.log', message)
                self.assertIn(stderr_text[:40], message)
                # message must preserve the semantic note about partial venv changes
                self.assertIn('源码尚未替换', message)
                self.assertIn('虚拟环境可能已部分变更', message)
                # pip log file must exist under the project runtime directory and hold stderr
                log_files = list((base / 'runtime' / 'updater' / 'baota').glob('pip-*.log'))
                self.assertTrue(log_files, 'pip 日志文件应写入 runtime/updater/baota/')
                self.assertIn(stderr_text, log_files[0].read_text(encoding='utf-8'))
                # three run calls: bootstrap + main install + retry
                self.assertEqual(len(call_number), 3)


    def test_online_update_installs_changed_dependencies_after_backup_before_source(self):
        from apps.system import baota_update

        events = []
        pid_file = Mock()
        pid_file.read_text.return_value = '123'
        release = {'version': '2.0', 'build': 'build-2', 'status': 'published',
                   'packageUrl': 'https://www.dtcall.cn/downloads/releases/release.zip', 'checksum': 'e' * 64}
        temporary = Mock()
        temporary.__enter__ = Mock(return_value='/work')
        temporary.__exit__ = Mock(return_value=False)

        def run_command(command, **_kwargs):
            if len(command) >= 3 and command[1:2] == ['manage.py']:
                events.append(('command', command[2]))
            return Mock(returncode=0, stdout='', stderr='')

        def signal_master(*_args):
            events.append('reload')

        patches = [
            patch.object(baota_update, 'BASE_DIR', Path('/project')),
            patch.object(baota_update, 'check_baota_target', return_value=(123, '1.0')),
            patch.object(baota_update, 'fetch_release_info_for_target', return_value={'release': release}),
            patch.object(baota_update, 'download_release_package', return_value={'success': True, 'file': '/release.zip'}),
            patch.object(baota_update, 'verify_release_package', return_value={'success': True}),
            patch.object(baota_update, 'extract_release_package', return_value={'success': True, 'staging_dir': '/stage'}),
            patch.object(baota_update, 'verify_staged_package', return_value=('2.0', 'build-2')),
            patch.object(baota_update, 'sha256_of_file', side_effect=['new', 'old']),
            patch.object(baota_update, 'backup_database', side_effect=lambda: (events.append('backup') or {'success': True, 'size_bytes': 1})),
            patch.object(baota_update.tempfile, 'TemporaryDirectory', return_value=temporary),
            patch.object(baota_update.tempfile, 'mkdtemp', return_value='/snapshot'),
            patch.object(baota_update.os, 'pidfd_open', return_value=9, create=True),
            patch.object(baota_update.os, 'close'),
            patch.object(baota_update.os, 'pidfd_send_signal', create=True),
            patch.object(baota_update.signal, 'pidfd_send_signal', side_effect=signal_master, create=True),
            patch.object(baota_update.signal, 'SIGHUP', 1, create=True),
            patch.object(baota_update, 'gunicorn_master'),
            patch.object(baota_update, 'install_baota_requirements', side_effect=lambda path: events.append(('install', path))),
            patch.object(baota_update, 'replace_application', side_effect=lambda *args: events.append('replace')),
            patch.object(baota_update.subprocess, 'run', side_effect=run_command),
            patch.object(baota_update, 'verify_running_baota'),
        ]
        with ExitStack() as stack:
            for patcher in patches:
                stack.enter_context(patcher)
            result = baota_update.apply_baota_update('2.0', pid_file, 'example.test', 8000)

        self.assertTrue(result['success'])
        self.assertEqual(events, [
            'backup', ('install', Path('/stage/requirements.txt')), 'replace',
            ('command', 'prepare_database'), ('command', 'ensure_default_flows'),
            ('command', 'collectstatic'), ('command', 'check'), 'reload',
        ])

    def test_wrong_project_cannot_be_signalled(self):
        from apps.system.baota_update import gunicorn_master

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            proc = root / 'proc' / '123'
            proc.mkdir(parents=True)
            (proc / 'status').write_text('Uid:\t1001 1001 1001 1001\n')
            (proc / 'cmdline').write_bytes(b'gunicorn: master [dtcall.wsgi:application]\0')
            with patch('apps.system.baota_update.os.geteuid', return_value=1001, create=True), \
                 patch('apps.system.baota_update.process_cwd', return_value=root / 'other'):
                with self.assertRaisesMessage(ValueError, '不属于'):
                    gunicorn_master(123, root / 'project', proc.parent)

    def test_job_persists_result_and_refuses_concurrent_update(self):
        from apps.system.baota_update import BaotaJobs

        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / 'state.json'
            apply = Mock(return_value={'success': True, 'new_version': '2.0'})
            jobs = BaotaJobs(state, apply)
            with patch('apps.system.baota_update.Thread') as thread:
                accepted = jobs.submit('2.0')
                self.assertTrue(accepted['pending'])
                self.assertFalse(jobs.submit('2.1')['success'])
                thread.call_args.kwargs['target'](*thread.call_args.kwargs['args'])
            result = json.loads(state.read_text(encoding='utf-8'))
            self.assertEqual(result['job_id'], accepted['job_id'])
            self.assertEqual(result['new_version'], '2.0')
            self.assertFalse(result['pending'])
            apply.assert_called_once_with('2.0')

    def test_agent_reexecutes_after_success_and_preserves_job_result(self):
        from apps.system.baota_update import BaotaJobs
        from apps.system.management.commands import run_baota_update_agent as agent

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            root.chmod(0o700)
            socket_path = root / 'agent.sock'
            state = root / 'job.json'
            argv = ['manage.py', 'run_baota_update_agent', '--pid-file', '/test/master.pid']
            server = Mock()
            fcntl = SimpleNamespace(flock=Mock(), LOCK_EX=1, LOCK_NB=2)
            private_dir = MagicMock(wraps=root)
            private_dir.__truediv__.side_effect = lambda name: root / name
            private_dir.lstat.return_value = SimpleNamespace(st_uid=1001, st_mode=0o40700)
            jobs = []

            def make_jobs(*args, **kwargs):
                jobs.append(BaotaJobs(*args, **kwargs))
                return jobs[-1]

            def serve():
                with patch('apps.system.baota_update.Thread') as thread:
                    accepted = jobs[-1].submit('2.0')
                    thread.call_args.kwargs['target'](*thread.call_args.kwargs['args'])
                    self.assertEqual(json.loads(state.read_text())['job_id'], accepted['job_id'])

            server.serve_forever.side_effect = serve
            def reexec(executable, command):
                self.assertFalse(socket_path.exists())
                self.assertFalse(json.loads(state.read_text())['pending'])
                self.assertEqual(command, [executable, *argv])
                server.shutdown.assert_called_once()

            with patch.object(agent, 'sys', SimpleNamespace(platform='linux', executable=sys.executable, argv=argv)), \
                 patch.object(agent.os, 'geteuid', return_value=1001, create=True), \
                 patch.object(agent.os, 'pidfd_open', create=True), \
                 patch.object(agent.os, 'fchmod', create=True), \
                 patch.object(agent, 'baota_agent_directory', return_value=private_dir), \
                 patch.dict(sys.modules, {'fcntl': fcntl}), \
                 patch.object(agent.socketserver, 'UnixStreamServer', create=True) as factory, \
                 patch.object(agent, 'BaotaJobs', side_effect=make_jobs), \
                 patch.object(agent, 'apply_baota_update', return_value={'success': True}), \
                 patch.object(agent.os, 'execv', side_effect=reexec) as execute:
                def listen(*_):
                    socket_path.touch()
                    return MagicMock(__enter__=Mock(return_value=server))

                factory.side_effect = listen
                agent.Command().handle(pid_file=root / 'master.pid', health_host='example.test',
                                       health_port=8000, check_target=False)
            execute.assert_called_once()

    def test_baota_agent_accepts_755_directory_but_rejects_shared_write(self):
        from apps.system.management.commands import run_baota_update_agent as agent

        argv = ['manage.py', 'run_baota_update_agent', '--pid-file', '/test/master.pid']
        fcntl = SimpleNamespace(flock=Mock(), LOCK_EX=1, LOCK_NB=2)
        for mode, allowed in ((0o700, True), (0o750, True), (0o755, True), (0o770, False), (0o777, False), (0o500, False)):
            with self.subTest(mode=oct(mode)):
                directory = MagicMock()
                directory.is_symlink.return_value = False
                directory.lstat.return_value = SimpleNamespace(st_uid=1001, st_mode=0o40000 | mode)
                checks = Mock()
                patches = (
                    patch.object(agent, 'sys', SimpleNamespace(platform='linux', executable=sys.executable, argv=argv)),
                    patch.object(agent.os, 'geteuid', return_value=1001, create=True),
                    patch.object(agent.os, 'pidfd_open', create=True),
                    patch.object(agent, 'baota_agent_directory', return_value=directory),
                    patch.dict(sys.modules, {'fcntl': fcntl}),
                    patch.object(agent, 'check_baota_target', checks),
                )
                with ExitStack() as stack:
                    for item in patches:
                        stack.enter_context(item)
                    if allowed:
                        agent.Command().handle(pid_file=Path.cwd() / 'master.pid', health_host='example.test',
                                               health_port=8000, check_target=True)
                        checks.assert_called_once()
                    else:
                        with self.assertRaisesMessage(agent.CommandError, '组/其他用户不可写'):
                            agent.Command().handle(pid_file=Path.cwd() / 'master.pid', health_host='example.test',
                                                   health_port=8000, check_target=True)
                        checks.assert_not_called()

    def test_baota_job_state_is_private_even_with_a_permissive_umask(self):
        from apps.system.baota_update import BaotaJobs

        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / 'job.json'
            if os.name == 'nt':
                with patch.object(Path, 'chmod') as chmod:
                    BaotaJobs(state, Mock())._write({'success': True})
                chmod.assert_called_once_with(0o600)
            else:
                BaotaJobs(state, Mock())._write({'success': True})
                self.assertEqual(state.stat().st_mode & 0o777, 0o600)

    @patch('apps.system.baota_update.backup_database', return_value={'success': False, 'error': 'offline'})
    @patch('apps.system.baota_update.verify_staged_package', return_value=('2.0', 'build-2'))
    @patch('apps.system.baota_update.extract_release_package', return_value={'success': True, 'staging_dir': '/stage'})
    @patch('apps.system.baota_update.verify_release_package', return_value={'success': True})
    @patch('apps.system.baota_update.download_release_package', return_value={'success': True, 'file': '/release.zip'})
    @patch('apps.system.baota_update.fetch_release_info_for_target')
    @patch('apps.system.baota_update.get_current_version', return_value='1.0')
    @patch('apps.system.baota_update.replace_application')
    def test_backup_failure_prevents_copy(self, replace, _current, fetch, *_):
        from apps.system.baota_update import apply_baota_update

        fetch.return_value = {'release': {'version': '2.0', 'build': 'build-2', 'status': 'published',
                              'packageUrl': 'https://www.dtcall.cn/downloads/releases/release.zip', 'checksum': 'e' * 64}}
        pid_file = Mock()
        pid_file.read_text.return_value = '123'
        with patch('apps.system.baota_update.check_baota_target', return_value=(123, '1.0')), \
             patch('apps.system.baota_update.tempfile.TemporaryDirectory') as work, \
             patch('apps.system.baota_update.sha256_of_file', return_value='same'):
            work.return_value.__enter__.return_value = '/work'
            with self.assertRaisesMessage(ValueError, '数据库备份失败'):
                apply_baota_update('2.0', pid_file, 'example.test', 8000)
        replace.assert_not_called()

    @override_settings(DTCALL_WSGI_RELEASE_IDENTITY=('1.0', 'old-worker'))
    @patch('apps.system.version_service.get_system_health', return_value={
        'status': 'healthy', 'version': '2.0', 'commit': 'on-disk',
    })
    def test_health_reports_running_worker_not_disk(self, _health):
        from apps.system.views import update_health_api

        request = RequestFactory().get('/system/version/health/')
        self.assertEqual(json.loads(update_health_api(request).content), {
            'status': 'healthy', 'version': '1.0', 'commit': 'old-worker',
        })
        local = RequestFactory().get('/system/version/health/', HTTP_X_DTCALL_BAOTA_HEALTH='1')
        self.assertEqual(len(json.loads(update_health_api(local).content)['instance']), 64)

    def test_native_dispatch_never_sends_an_offline_archive_path(self):
        from apps.system.update_agent import dispatch_update_action

        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {'DTCALL_UPDATE_AGENT_URL': ''}), \
             patch('apps.system.update_agent.baota_agent_directory', return_value=Path(directory)), \
             patch('apps.system.update_agent.socket.AF_UNIX', 1, create=True), \
             patch('apps.system.update_agent.socket.socket') as connect:
            self.assertFalse(dispatch_update_action('offline-import', {'zip_path': 'other.zip'})['success'])
            connect.assert_not_called()
            connection = connect.return_value.__enter__.return_value
            connection.makefile.return_value.__enter__.return_value.readline.return_value = b'{"success":true,"pending":true}'
            self.assertTrue(dispatch_update_action('online-update', {'target_version': '2.0'})['pending'])
            self.assertEqual(json.loads(connection.sendall.call_args.args[0]), {'target_version': '2.0'})

    def test_sqlite_backup_includes_committed_wal_transactions(self):
        from contextlib import closing
        from apps.system.update_center_service import backup_database

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = root / 'data.sqlite3'
            with closing(sqlite3.connect(db)) as live:
                live.execute('PRAGMA journal_mode=WAL')
                live.execute('CREATE TABLE sample (value integer)')
                live.execute('INSERT INTO sample VALUES (7)')
                live.commit()
                with override_settings(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': db}}), \
                     patch('apps.system.update_center_service.BASE_DIR', root):
                    result = backup_database()
                self.assertTrue(result['success'])
                with closing(sqlite3.connect(result['file'])) as backup:
                    self.assertEqual(backup.execute('SELECT value FROM sample').fetchall(), [(7,)])
