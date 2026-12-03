"""Run database preparation before Gunicorn forks or reloads workers."""

import os
import subprocess
import sys
from pathlib import Path


def prepare_database(server):
    root = Path(__file__).resolve().parent.parent
    identity = {}
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        identity.update(user=server.cfg.uid, group=server.cfg.gid, extra_groups=[])
        if server.cfg.initgroups:
            import pwd
            identity['extra_groups'] = os.getgrouplist(pwd.getpwuid(server.cfg.uid).pw_name, server.cfg.gid)
    server.log.info('Preparing DTCall database before starting workers')
    subprocess.run([sys.executable, str(root / 'manage.py'), 'prepare_database', '--startup'],
                   cwd=root, check=True, **identity)
