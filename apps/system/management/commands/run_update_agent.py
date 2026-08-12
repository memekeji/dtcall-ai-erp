"""Run the internal privileged HTTP endpoint used for system updates."""

from __future__ import annotations

import hmac
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from django.core.management.base import BaseCommand

from apps.system.update_agent import (
    SUPPORTED_ACTIONS,
    UPDATE_AGENT_TOKEN_HEADER,
    execute_update_action,
    update_agent_token,
)


class Command(BaseCommand):
    help = "Run the internal privileged DTCall update agent"

    def add_arguments(self, parser):
        parser.add_argument("--host", default="0.0.0.0")
        parser.add_argument("--port", type=int, default=9010)

    def handle(self, *args, **options):
        expected_token = update_agent_token()

        class UpdateAgentRequestHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def send_json(self, status_code, payload):
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/health":
                    self.send_json(200, {"status": "ok"})
                    return
                self.send_json(404, {"success": False, "error": "更新代理接口不存在"})

            def do_POST(self):
                token = self.headers.get(UPDATE_AGENT_TOKEN_HEADER, "")
                if not hmac.compare_digest(token, expected_token):
                    self.send_json(403, {"success": False, "error": "更新代理鉴权失败"})
                    return

                prefix = "/v1/updates/"
                if not self.path.startswith(prefix):
                    self.send_json(404, {"success": False, "error": "更新代理接口不存在"})
                    return
                action = self.path[len(prefix):]
                if action not in SUPPORTED_ACTIONS:
                    self.send_json(404, {"success": False, "error": "更新代理操作不存在"})
                    return

                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length > 1024 * 1024:
                        raise ValueError("请求体过大")
                    payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                    if not isinstance(payload, dict):
                        raise ValueError("请求体必须是 JSON 对象")
                except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
                    self.send_json(400, {"success": False, "error": f"更新代理请求无效: {exc}"})
                    return

                result = execute_update_action(action, payload)
                self.send_json(200 if result.get("success") else 500, result)

        server = ThreadingHTTPServer((options["host"], options["port"]), UpdateAgentRequestHandler)
        self.stdout.write(f"DTCall update agent listening on {options['host']}:{options['port']}")
        try:
            server.serve_forever()
        finally:
            server.server_close()
