"""Internal client and action dispatcher for privileged release updates."""

from __future__ import annotations

import os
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


def dispatch_update_action(action: str, payload: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
    """Send an update action to the internal privileged agent when configured."""
    if action not in SUPPORTED_ACTIONS:
        return {"success": False, "error": f"不支持的更新操作: {action}"}

    base_url = update_agent_url()
    if not base_url:
        return None

    try:
        response = requests.post(
            f"{base_url}/v1/updates/{action}",
            json=payload or {},
            headers={UPDATE_AGENT_TOKEN_HEADER: update_agent_token()},
            timeout=UPDATE_AGENT_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            return {"success": False, "error": "更新代理返回了无效响应"}
        return result
    except requests.RequestException as exc:
        return {"success": False, "error": f"更新代理不可用: {exc}"}
    except ValueError:
        return {"success": False, "error": "更新代理返回了无效 JSON"}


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
