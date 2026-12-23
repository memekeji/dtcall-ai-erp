from ._base import *  # noqa: F401,F403


class ProjectMCPCapabilityAPIView(LoginRequiredMixin, View):
    """项目 MCP 能力目录 API。"""

    def get(self, request):
        from apps.ai.services.project_mcp_service import project_mcp_service
        from apps.ai.services.mcp_runtime import project_mcp_runtime

        query = request.GET.get('q', '')
        capabilities = project_mcp_runtime.capabilities(request.user)
        allowed_ids = {item['id'] for item in capabilities}
        matched_capabilities = project_mcp_service.match_capabilities(
            query,
            {},
        ) if query else []
        matched_capabilities = [item for item in matched_capabilities if item['id'] in allowed_ids]
        return JsonResponse({
            'success': True,
            'protocol': 'project-mcp',
            'total': len(capabilities),
            'capabilities': capabilities,
            'matched_capabilities': matched_capabilities,
        })


class ProjectMCPToolsAPIView(LoginRequiredMixin, View):
    """Stateless Streamable HTTP transport using the current login and CSRF."""

    def get(self, request):
        response = HttpResponse(status=405)
        response['Allow'] = 'POST'
        return response

    def post(self, request):
        from urllib.parse import urlsplit
        from apps.ai.services.mcp_runtime import PROTOCOL_VERSION, active_user, project_mcp_runtime, tool_result
        from apps.ai.services.operation_service import operation_service

        if not active_user(request.user):
            return self._error(None, -32001, '当前登录用户已停用', 403)
        origin = request.headers.get('Origin')
        if origin and urlsplit(origin).netloc != request.get_host():
            return self._error(None, -32001, '不允许跨站调用业务工具', 403)
        version = request.headers.get('MCP-Protocol-Version')
        if version and version != PROTOCOL_VERSION:
            return self._error(None, -32600, '不支持的 MCP 协议版本', 400)
        try:
            payload = json.loads(request.body)
        except (ValueError, UnicodeDecodeError):
            return self._error(None, -32700, 'JSON 解析失败', 400)
        if not isinstance(payload, dict) or payload.get('jsonrpc') != '2.0' or not isinstance(payload.get('method'), str):
            return self._error(None, -32600, '请求必须是 JSON-RPC 2.0 对象', 400)
        request_id = payload.get('id')
        method = payload['method']
        params = payload.get('params', {})
        if not isinstance(params, dict) or (request_id is not None and type(request_id) not in (int, str)):
            return self._error(None, -32600, '请求参数或 ID 无效', 400)
        if 'id' not in payload:
            # Notifications must never create operation previews or run business tools.
            return HttpResponse(status=202)
        try:
            if method == 'initialize':
                result = {
                    'protocolVersion': PROTOCOL_VERSION,
                    'capabilities': {'tools': {'listChanged': False}},
                    'serverInfo': {'name': 'dtcall-business-mcp', 'version': '1.0'},
                }
            elif method == 'ping':
                result = {}
            elif method == 'tools/list':
                result = {'tools': project_mcp_runtime.list_tools(request.user)}
            elif method == 'tools/call':
                try:
                    result = project_mcp_runtime.call_tool(request.user, params.get('name', ''), params.get('arguments', {}))
                except (ValueError, PermissionError) as exc:
                    result = {'success': False, 'message': str(exc)}
                if result.get('requires_confirmation') and result.get('action_plan'):
                    operation = operation_service.create_preview_operation(
                        request.user, None, None, None, result,
                    )
                    if operation:
                        result['operation_id'] = operation.id
                        result['confirmation']['token'] = operation.confirmation_token
                result = tool_result(result)
            else:
                return self._error(request_id, -32601, '方法不支持', 200)
            return JsonResponse({'jsonrpc': '2.0', 'id': request_id, 'result': result})
        except Exception:
            logger.exception('MCP工具调用失败')
            return self._error(request_id, -32603, 'MCP工具调用失败，请稍后重试', 500)

    @staticmethod
    def _error(request_id, code, message, status):
        return JsonResponse({'jsonrpc': '2.0', 'id': request_id,
                             'error': {'code': code, 'message': message}}, status=status)
