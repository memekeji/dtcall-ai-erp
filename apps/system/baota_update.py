"""Project-scoped, unprivileged Linux executor for native Gunicorn deployments."""

import hashlib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import urlsplit
from uuid import uuid4

import requests

from apps.system.release_guard import verify_candidate, remove_legacy_sources

from apps.system.update_center_service import (
    BASE_DIR, backup_database, compare_versions, download_release_package,
    extract_release_package, fetch_release_info_for_target, get_current_commit, get_current_version,
    read_manifest, sha256_of_file, verify_release_package,
)

logger = logging.getLogger(__name__)
BAOTA_PIP_INDEX_URL = 'https://mirrors.aliyun.com/pypi/simple/'


def process_cwd(proc):
    return (proc / 'cwd').resolve(strict=True)


def gunicorn_master(pid, root, proc_root=Path('/proc')):
    if pid <= 1 or not os.geteuid():
        raise ValueError('更新执行器不得以 root 运行，且须配置有效的 Gunicorn 主进程 PID')
    proc = proc_root / str(pid)
    uid = re.search(r'^Uid:\s+(\d+)\s+(\d+)', (proc / 'status').read_text(), re.M)
    command = (proc / 'cmdline').read_bytes().split(b'\0')
    if (not uid or any(int(value) != os.geteuid() for value in uid.groups())
            or process_cwd(proc) != root.resolve()):
        raise ValueError('Gunicorn PID 不属于本项目或运行用户')
    if not command[0].startswith(b'gunicorn: master [') or b'dtcall.wsgi:application' not in command[0]:
        # With setproctitle disabled, master and workers can have identical argv.
        # Reject a Gunicorn parent so a stale PID file cannot select a worker.
        parent = re.search(r'^PPid:\s+(\d+)', (proc / 'status').read_text(), re.M)
        parent_cmd = (proc_root / parent[1] / 'cmdline').read_bytes() if parent else b''
        if (b'gunicorn' not in b' '.join(command).lower() or b'dtcall.wsgi:application' not in command
                or command[0].startswith(b'gunicorn: worker') or b'gunicorn' in parent_cmd.lower()):
            raise ValueError('PID 文件未指向本项目的 Gunicorn 主进程')
    return proc


def verify_staged_package(stage, release):
    verify_candidate(stage)
    manifest = read_manifest(stage)
    version = (stage / 'VERSION').read_text(encoding='utf-8').strip()
    build = (stage / 'BUILD').read_text(encoding='utf-8').strip()
    if (not build or version != manifest.get('version') or version != release.get('version')
            or build != manifest.get('build') or build != release.get('build')):
        raise ValueError('更新包版本或 BUILD 与官网发布记录不一致')
    checksums = {}
    for line in (stage / 'checksums.sha256').read_text(encoding='utf-8').splitlines():
        digest, name = line.split('  ', 1)
        if name in checksums or not re.fullmatch(r'[a-f0-9]{64}', digest):
            raise ValueError('更新包校验清单无效')
        checksums[name] = digest
    files = {file.relative_to(stage).as_posix(): file for file in stage.rglob('*') if file.is_file()}
    files.pop('checksums.sha256')
    if files.keys() != checksums.keys() or any(sha256_of_file(path) != checksums[name] for name, path in files.items()):
        raise ValueError('更新包文件与校验清单不一致')
    voice_manifest = 'runtime/voice/models.json'
    if not {'manage.py', 'dtcall/wsgi.py', 'requirements.txt', voice_manifest} <= files.keys():
        raise ValueError('更新包缺少运行文件或离线语音模型清单')
    voice_files = json.loads(files[voice_manifest].read_text(encoding='utf-8')).get('files')
    if not isinstance(voice_files, dict) or not voice_files or any(
        checksums.get(f'runtime/voice/{name}') != digest for name, digest in voice_files.items()
    ):
        raise ValueError('离线语音模型清单不一致')
    return version, build


def replace_application(stage, root, snapshot):
    verify_candidate(stage)
    exclude = ['.env', '.env.*', '.git', 'media/', 'runtime/', 'staticfiles/', 'logs/',
               'backups/', '*.sqlite3*', '__pycache__/', '*.pid', '.venv/', 'venv/']
    command = ['rsync', '-a', '--no-owner', '--no-group', *[f'--exclude={name}' for name in exclude]]
    # Preserve mutable files and unknown panel metadata. No --delete on the running tree.
    subprocess.run([*command, f'{root}/', f'{snapshot}/'], check=True, timeout=240)
    remove_legacy_sources(root)
    subprocess.run([*command, '--chmod=go+rX', f'{stage}/', f'{root}/'], check=True, timeout=240)
    voice = root / 'runtime' / 'voice'
    voice.mkdir(parents=True, exist_ok=True)
    subprocess.run(['rsync', '-a', '--no-owner', '--no-group', '--chmod=go+rX', f'{stage}/runtime/voice/', f'{voice}/'],
                   check=True, timeout=240)


def baota_instance_id(root):
    return hashlib.sha256(str(root.resolve()).encode()).hexdigest()


def verify_running_baota(host, port, version, build, *, timeout=60):
    with requests.Session() as session:
        session.trust_env = False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                response = session.get(f'http://127.0.0.1:{port}/system/version/health/',
                                       headers={'Host': host, 'X-Forwarded-Proto': 'https', 'X-DTCall-Baota-Health': '1'},
                                       timeout=3, allow_redirects=False)
                if response.status_code == 200:
                    health = response.json()
                    if (isinstance(health, dict) and health.get('status') == 'healthy'
                            and health.get('instance') == baota_instance_id(BASE_DIR)
                            and health.get('version') == version and health.get('commit') == build):
                        return
            except (requests.RequestException, ValueError):
                pass
            time.sleep(2)
    raise ValueError('未确认新构建已运行。请核对宝塔项目健康端口、域名和 Gunicorn preload 设置')


def check_baota_target(pid_file, host, port):
    pid = int(pid_file.read_text(encoding='utf-8').strip())
    gunicorn_master(pid, BASE_DIR)
    current = get_current_version()
    with_pidfd = os.pidfd_open(pid)
    os.close(with_pidfd)
    verify_running_baota(host, port, current, get_current_commit(), timeout=8)
    return pid, current


def baota_pip_log_path():
    directory = BASE_DIR / 'runtime' / 'updater' / 'baota'
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f'pip-{time.strftime("%Y%m%d_%H%M%S")}.log'


def baota_pip_bootstrap_command():
    return [
        sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input',
        '--index-url', BAOTA_PIP_INDEX_URL, '--upgrade', 'pip', 'setuptools', 'wheel',
    ]


def baota_pip_install_command(requirements_file):
    return [
        sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input',
        '--index-url', BAOTA_PIP_INDEX_URL, '--timeout', '30', '--retries', '3',
        '--prefer-binary', '-r', str(requirements_file),
    ]


def install_baota_requirements(requirements_file):
    log_path = baota_pip_log_path()

    def execute(command):
        try:
            result = subprocess.run(command, cwd=BASE_DIR, check=True, timeout=2400,
                                    capture_output=True, text=True)
        except subprocess.CalledProcessError as exc:
            with log_path.open('a', encoding='utf-8') as handle:
                handle.write(f'$ {" ".join(command)}\n{(exc.stdout or "")}\n{(exc.stderr or "")}\n\n')
            raise
        with log_path.open('a', encoding='utf-8') as handle:
            handle.write(f'$ {" ".join(command)}\n{(result.stdout or "")}\n{(result.stderr or "")}\n\n')
        return result

    def tail_of(exc):
        return (exc.stderr or exc.stdout or '').strip()[-600:]

    try:
        try:
            execute(baota_pip_bootstrap_command())
        except subprocess.CalledProcessError as exc:
            # Baota hosts often ship stale pip/setuptools that cannot build modern metadata.
            # A failed bootstrap is not fatal: the main install still gets a chance.
            logger.warning('pip/setuptools/wheel 引导升级失败，继续尝试主安装：%s', tail_of(exc))
        try:
            execute(baota_pip_install_command(requirements_file))
        except subprocess.CalledProcessError as first:
            logger.warning('依赖主安装失败（pip 退出码 %s），引导升级后自愈重试一次', first.returncode)
            try:
                execute(baota_pip_install_command(requirements_file))
            except subprocess.CalledProcessError as final:
                raise ValueError(
                    f'Python 依赖安装失败（pip 退出码 {final.returncode}），源码尚未替换，'
                    f'但虚拟环境可能已部分变更；pip 日志：{log_path}；pip 输出尾部：{tail_of(final)}'
                ) from final
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            f'Python 依赖安装超时，源码尚未替换，但虚拟环境可能已部分变更；pip 日志：{log_path}；请检查宝塔执行器日志'
        ) from exc


def apply_baota_update(version, pid_file, host, port):
    pid, current = check_baota_target(pid_file, host, port)
    if compare_versions(version, current) <= 0:
        raise ValueError('只允许升级到高于当前版本的官网发布版本')
    release = fetch_release_info_for_target(version).get('release') or {}
    checksum = str(release.get('checksum', '')).lower()
    url = urlsplit(release.get('packageUrl') or '')
    if (release.get('status') != 'published' or release.get('version') != version
            or not re.fullmatch(r'[a-f0-9]{64}', checksum)
            or url.scheme != 'https' or url.netloc != 'www.dtcall.cn'
            or not url.path.startswith('/downloads/releases/')):
        raise ValueError('官网发布记录未提供可信的已发布更新包及 SHA-256')

    def checked(result):
        if not result.get('success'):
            raise ValueError(result.get('error') or '更新操作失败')
        return result

    # Keep archives and extraction local to this job, including on failed downloads.
    with tempfile.TemporaryDirectory(prefix='baota-update-', dir=BASE_DIR / 'runtime' / 'updater' / 'baota') as temporary:
        work = Path(temporary)
        package = Path(checked(download_release_package(release, allow_redirects=False, destination=work / 'release.zip'))['file'])
        checked(verify_release_package(package, checksum))
        stage = Path(checked(extract_release_package(package, destination=work / 'source'))['staging_dir'])
        version, build = verify_staged_package(stage, release)
        requirements_changed = sha256_of_file(stage / 'requirements.txt') != sha256_of_file(BASE_DIR / 'requirements.txt')
        backup = backup_database()
        if not backup.get('success') or not backup.get('size_bytes'):
            raise ValueError(f"数据库备份失败：{backup.get('error') or '备份为空'}，未替换应用文件")
        snapshot = Path(tempfile.mkdtemp(prefix='baota-', dir=BASE_DIR / 'backups')).resolve()
        # Hold a kernel reference so a recycled PID can never receive the reload signal.
        pidfd = os.pidfd_open(pid)
        try:
            gunicorn_master(pid, BASE_DIR)
            if requirements_changed:
                install_baota_requirements(stage / 'requirements.txt')
            replace_application(stage, BASE_DIR, snapshot)
            for args in (('prepare_database',), ('ensure_default_flows',), ('collectstatic', '--noinput'), ('check',)):
                subprocess.run([sys.executable, 'manage.py', *args], cwd=BASE_DIR, check=True, timeout=600)
            if int(pid_file.read_text(encoding='utf-8').strip()) != pid:
                raise ValueError('Gunicorn 主进程在升级中发生变化，未发送重载信号')
            gunicorn_master(pid, BASE_DIR)
            signal.pidfd_send_signal(pidfd, signal.SIGHUP)
            verify_running_baota(host, port, version, build)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            # Database migrations may already have run. Never auto-restore just the source.
            raise ValueError(f'未确认升级完成：{exc}。请由宿主管理员检查；源码备份：{snapshot}') from exc
        finally:
            os.close(pidfd)
        return {'success': True, 'new_version': version, 'build': build}


class BaotaJobs:
    def __init__(self, state, apply, on_success=None):
        self.state = state
        self.apply = apply
        self.on_success = on_success
        self.lock = Lock()
        self.running = False

    def _write(self, result):
        temporary = self.state.with_suffix('.tmp')
        temporary.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
        temporary.chmod(0o600)
        temporary.replace(self.state)

    def submit(self, version):
        if not isinstance(version, str) or not re.fullmatch(r'[0-9][a-zA-Z0-9._+-]{0,63}', version):
            return {'success': False, 'error': '目标版本格式无效'}
        with self.lock:
            if self.running:
                return {'success': False, 'error': '当前项目已有更新任务运行中'}
            result = {'success': True, 'pending': True, 'job_id': uuid4().hex}
            self._write(result)
            self.running = True
            Thread(target=self._run, args=(result['job_id'], version)).start()
            return result

    def _run(self, job_id, version):
        try:
            result = self.apply(version)
        except Exception as exc:
            logger.exception('Baota update failed')
            result = {'success': False, 'error': str(exc) if isinstance(exc, ValueError) else '升级执行失败，请检查本项目执行器日志'}
        with self.lock:
            self._write({**result, 'pending': False, 'job_id': job_id})
            self.running = bool(result.get('success') and self.on_success)
        if self.running:
            self.on_success()
