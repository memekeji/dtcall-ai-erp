"""Serve a single native deployment over its private Unix socket."""

import json
import os
import re
import socketserver
import sys
from functools import partial
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.system.baota_update import BaotaJobs, apply_baota_update, check_baota_target
from apps.system.update_agent import baota_agent_directory


class Command(BaseCommand):
    help = 'Run the local non-root Baota update executor'

    def add_arguments(self, parser):
        parser.add_argument('--pid-file', type=Path, required=True)
        parser.add_argument('--health-host', required=True)
        parser.add_argument('--health-port', type=int, required=True)
        parser.add_argument('--check-target', action='store_true')

    def handle(self, *args, **options):
        host, port, pid_file = (options[key] for key in ('health_host', 'health_port', 'pid_file'))
        if (sys.platform != 'linux' or not os.geteuid() or not hasattr(os, 'pidfd_open')
                or not pid_file.is_absolute() or not 0 < port <= 65535
                or not re.fullmatch(r'[0-9a-zA-Z.-]+(?::[0-9]{1,5})?', host)):
            raise CommandError('需要 Linux、非 root 用户、Gunicorn PID 文件与合法的本机健康检查参数')
        import fcntl

        directory = baota_agent_directory()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory_stat = directory.lstat()
        if (directory.is_symlink() or directory_stat.st_uid != os.geteuid()
                or (directory_stat.st_mode & 0o700) != 0o700 or (directory_stat.st_mode & 0o022)):
            raise CommandError('宝塔执行器目录必须归当前用户所有、属主可读写执行且组/其他用户不可写')
        socket_path = directory / 'agent.sock'
        if len(os.fsencode(socket_path)) >= 108:
            raise CommandError('本项目目录太长，无法创建宝塔执行器套接字')
        state = directory / 'job.json'
        if options['check_target']:
            try:
                check_baota_target(pid_file, host, port)
            except (OSError, ValueError) as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write('已核验 Gunicorn 主进程与本机健康接口')
            return

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.request.settimeout(3)
                try:
                    request = json.loads(self.rfile.readline(1024))
                    result = jobs.submit(request['target_version'])
                except (OSError, ValueError, KeyError, TypeError):
                    result = {'success': False, 'error': '宝塔执行器请求无效'}
                self.wfile.write(json.dumps(result, ensure_ascii=False).encode('utf-8') + b'\n')

        with (directory / 'agent.lock').open('a') as lock:
            os.fchmod(lock.fileno(), 0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise CommandError('本项目的更新执行器已经运行') from exc
            jobs = BaotaJobs(state, partial(apply_baota_update, pid_file=pid_file, host=host, port=port),
                             on_success=lambda: server.shutdown())
            if state.exists():
                previous = json.loads(state.read_text(encoding='utf-8'))
                if previous.get('pending'):
                    jobs._write({'job_id': previous['job_id'], 'pending': False, 'success': False,
                                 'error': '执行器在升级期间中断，请检查部署状态和日志，不会自动重试'})
            socket_path.unlink(missing_ok=True)
            with socketserver.UnixStreamServer(str(socket_path), Handler) as server:
                socket_path.chmod(0o600)
                try:
                    server.serve_forever()
                finally:
                    socket_path.unlink(missing_ok=True)
            if jobs.running:
                # exec keeps the PID tracked by the panel; the non-inheritable lock closes on exec.
                os.execv(sys.executable, [sys.executable, *sys.argv])
