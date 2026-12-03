"""Internal client and action dispatcher for privileged release updates."""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Any, Optional

import requests
from django.conf import settings

from apps.system.update_center_service import (
    backup_database,
    perform_offline_import,
    perform_online_update,
    perform_rollback,
)


UPDATE_AGENT_URL_ENV = "DTCALL_UPDATE_AGENT_URL"
UPDATE_AGENT_TOKEN_ENV = "DTCALL_UPDATE_AGENT_TOKEN"
UPDATE_AGENT_TOKEN_HEADER = "X-DTCall-Update-Agent-Token"
UPDATE_AGENT_TIMEOUT_SECONDS = 900
SUPPORTED_ACTIONS = {"backup", "offline-import", "online-update", "rollback"}


def update_agent_url() -> str:
    return os.environ.get(UPDATE_AGENT_URL_ENV, "").strip().rstrip("/")


def update_agent_token() -> str:
    return os.environ.get(UPDATE_AGENT_TOKEN_ENV, "").strip() or settings.SECRET_KEY


def baota_agent_directory() -> Path:
    return Path(settings.BASE_DIR) / 'runtime' / 'updater' / 'baota'


def uses_baota_agent():
    return not update_agent_url() and baota_agent_directory().is_dir()


def baota_job_status(job_id):
    try:
        result = json.loads((baota_agent_directory() / 'job.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return result if isinstance(result, dict) and result.get('job_id') == job_id else None


def dispatch_baota_action(action, payload):
    if action != 'online-update':
        return {'success': False, 'error': '宝塔执行器仅支持官网在线升级；离线包、备份及恢复请使用宿主管理流程'}
    try:
        if not hasattr(socket, 'AF_UNIX'):
            raise OSError('Unix sockets are unavailable')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(5)
            connection.connect(str(baota_agent_directory() / 'agent.sock'))
            connection.sendall(json.dumps({'target_version': payload.get('target_version')}).encode('utf-8') + b'\n')
            with connection.makefile('rb') as response:
                result = json.loads(response.readline(8192))
            if not isinstance(result, dict):
                raise ValueError('invalid response')
            return result
    except (OSError, ValueError):
        return {'success': False, 'error_code': 'update_agent_unavailable',
                'error': '本项目的宝塔更新执行器不可用，请检查对应 dtcall-baota-update 服务及日志'}


def update_agent_setup_message() -> str:
    """Return the remediation required when a web process cannot reach the agent."""
    return (
        "更新代理未启用，Web 服务无权直接更新 /opt/dtcall。"
        "如果当前使用 Docker Compose，请在项目目录执行 docker compose up -d update-agent，"
        "并用 docker compose logs update-agent 检查启动失败原因；宝塔 Gunicorn 请参照 UPDATE_BOOTSTRAP.md 注册宝塔专用执行器，不要启动 Compose。"
    )


def dispatch_update_action(action: str, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Send an update action to the internal privileged agent.

    Release operations must never fall back to the web process: its container
    deliberately has no host deployment directory or Docker socket access.
    """
    if action not in SUPPORTED_ACTIONS:
        return {"success": False, "error": f"不支持的更新操作: {action}"}

    base_url = update_agent_url()
    if not base_url:
        if uses_baota_agent():
            return dispatch_baota_action(action, payload or {})
        return {"success": False, "error": update_agent_setup_message(), "error_code": "update_agent_unavailable"}

    try:
        response = requests.post(
            f"{base_url}/v1/updates/{action}",
            json=payload or {},
            headers={UPDATE_AGENT_TOKEN_HEADER: update_agent_token()},
            timeout=UPDATE_AGENT_TIMEOUT_SECONDS,
        )
        result = response.json()
        if not isinstance(result, dict):
            return {"success": False, "error": "更新代理返回了无效响应"}
        return result
    except (requests.RequestException, ValueError) as exc:
        return {
            "success": False,
            "error": f"更新代理不可用 ({exc})。{update_agent_setup_message()}",
            "error_code": "update_agent_unavailable",
        }


def execute_update_action(action: str, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Execute an action inside the privileged update-agent process."""
    payload = payload or {}
    if action == "backup":
        return backup_database()
    if action == "offline-import":
        zip_path = str(payload.get("zip_path") or "").strip()
        if not zip_path:
            return {"success": False, "error": "缺少离线更新包路径"}
        return perform_offline_import(zip_path)
    if action == "online-update":
        target_version = payload.get("target_version")
        return perform_online_update(target_version=target_version)
    if action == "rollback":
        return perform_rollback()
    return {"success": False, "error": f"不支持的更新操作: {action}"}
