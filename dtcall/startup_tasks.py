import os
import subprocess
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


def _legacy_workers_disabled():
    """总开关：默认关闭，改为由 Celery beat 调度对应单次迭代任务。"""
    return not env_bool('AUTO_START_LEGACY_WORKERS', False)


def _should_skip_auto_start():
    if _legacy_workers_disabled():
        return True
    if not env_bool('AUTO_START_PROJECT_RISK_REFRESH_SCHEDULER', True):
        return True
    if os.environ.get('DTCALL_PROJECT_RISK_SCHEDULER_CHILD') == '1':
        return True
    if os.environ.get('DTCALL_PROJECT_RISK_SCHEDULER_STARTED') == '1':
        return True
    return False


def _is_context_enabled(context):
    raw_contexts = os.environ.get(
        'PROJECT_RISK_REFRESH_AUTOSTART_CONTEXTS',
        'runserver',
    )
    enabled_contexts = {
        item.strip().lower()
        for item in raw_contexts.split(',')
        if item.strip()
    }
    return context.lower() in enabled_contexts


def _build_scheduler_command():
    hour = os.environ.get('PROJECT_RISK_REFRESH_HOUR', '12').strip() or '12'
    minute = os.environ.get('PROJECT_RISK_REFRESH_MINUTE', '0').strip() or '0'
    sleep_step = os.environ.get('PROJECT_RISK_REFRESH_SLEEP_STEP', '60').strip() or '60'
    return [
        sys.executable,
        str(BASE_DIR / 'manage.py'),
        'run_project_risk_refresh_scheduler',
        '--hour',
        hour,
        '--minute',
        minute,
        '--sleep-step',
        sleep_step,
    ]

def _should_skip_acquisition_worker_auto_start():
    if _legacy_workers_disabled():
        return True
    if not env_bool('AUTO_START_ACQUISITION_WORKER', True):
        return True
    if os.environ.get('DTCALL_ACQUISITION_WORKER_CHILD') == '1':
        return True
    if os.environ.get('DTCALL_ACQUISITION_WORKER_STARTED') == '1':
        return True
    return False


def _build_acquisition_worker_command():
    poll_seconds = (
        os.environ.get('ACQUISITION_WORKER_POLL_SECONDS', '5').strip() or '5'
    )
    return [
        sys.executable,
        str(BASE_DIR / 'manage.py'),
        'run_acquisition_worker',
        '--poll-seconds',
        poll_seconds,
    ]


def _subprocess_kwargs(env):
    kwargs = {
        'cwd': str(BASE_DIR),
        'env': env,
        'stdin': subprocess.DEVNULL,
        'stdout': subprocess.DEVNULL,
        'stderr': subprocess.DEVNULL,
    }

    if os.name == 'nt':
        kwargs['creationflags'] = (
            subprocess.CREATE_NEW_PROCESS_GROUP |
            subprocess.DETACHED_PROCESS |
            subprocess.CREATE_NO_WINDOW
        )
    else:
        kwargs['start_new_session'] = True
    return kwargs


def start_project_risk_scheduler_subprocess(*, context='runserver'):
    if _should_skip_auto_start():
        return False
    if not _is_context_enabled(context):
        return False

    if context == 'runserver':
        if len(sys.argv) < 2 or sys.argv[1] != 'runserver':
            return False

    env = os.environ.copy()
    env['DTCALL_PROJECT_RISK_SCHEDULER_CHILD'] = '1'
    env['DTCALL_SKIP_STARTUP_MIGRATE'] = '1'

    subprocess.Popen(_build_scheduler_command(), **_subprocess_kwargs(env))
    os.environ['DTCALL_PROJECT_RISK_SCHEDULER_STARTED'] = '1'
    return True


def _should_skip_knowledge_worker_auto_start():
    if _legacy_workers_disabled():
        return True
    if not env_bool('AUTO_START_KNOWLEDGE_WORKER', True):
        return True
    if os.environ.get('DTCALL_KNOWLEDGE_WORKER_CHILD') == '1':
        return True
    if os.environ.get('DTCALL_KNOWLEDGE_WORKER_STARTED') == '1':
        return True
    return False


def _build_knowledge_worker_command():
    poll_seconds = (
        os.environ.get('KNOWLEDGE_WORKER_POLL_SECONDS', '2').strip() or '2'
    )
    return [
        sys.executable,
        str(BASE_DIR / 'manage.py'),
        'run_knowledge_worker',
        '--poll-seconds',
        poll_seconds,
    ]


def start_knowledge_worker_subprocess(*, context='runserver'):
    if _should_skip_knowledge_worker_auto_start():
        return False

    if context == 'runserver':
        if len(sys.argv) < 2 or sys.argv[1] != 'runserver':
            return False

    env = os.environ.copy()
    env['DTCALL_KNOWLEDGE_WORKER_CHILD'] = '1'
    env['DTCALL_SKIP_STARTUP_MIGRATE'] = '1'

    subprocess.Popen(
        _build_knowledge_worker_command(),
        **_subprocess_kwargs(env),
    )
    os.environ['DTCALL_KNOWLEDGE_WORKER_STARTED'] = '1'
    return True


def start_acquisition_worker_subprocess(*, context='runserver'):
    if _should_skip_acquisition_worker_auto_start():
        return False

    if context == 'runserver':
        if len(sys.argv) < 2 or sys.argv[1] != 'runserver':
            return False

    env = os.environ.copy()
    env['DTCALL_ACQUISITION_WORKER_CHILD'] = '1'
    env['DTCALL_SKIP_STARTUP_MIGRATE'] = '1'

    subprocess.Popen(
        _build_acquisition_worker_command(),
        **_subprocess_kwargs(env),
    )
    os.environ['DTCALL_ACQUISITION_WORKER_STARTED'] = '1'
    return True
