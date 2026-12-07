"""Fixed MCP operations backed by existing JSON business endpoints.

The registry is intentionally explicit.  It is not an HTTP proxy: callers can
only invoke routes listed here and every operation is checked against the
logged-in user's permission before the native view is called.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.http import JsonResponse
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory
from django.urls import NoReverseMatch, Resolver404, reverse, resolve
from django.db import transaction


TARGET_RELATIONS = {
    'inventory.StockIn': ['items'], 'inventory.StockOut': ['items'],
    'inventory.StockTransfer': ['items'], 'inventory.StockCheck': ['items'],
    'inventory.PurchaseOrder': ['items'], 'inventory.SalesOrder': ['items'],
    'inventory.Shipment': ['items'], 'inventory.DeliveryNote': ['items', 'imported_fees'],
    'hrbp.CandidatePipeline': ['onboarding', 'exams'],
    'hrbp.CandidateExam': ['answers'], 'hrbp.OnlineExam': ['questions'],
    'hrbp.QuestionBankGroup': ['questions'], 'marketing.MarketingCampaign': ['journey_steps'],
}


def payroll_operations():
    from apps.ai.services.native_workflows import obj, ID
    operations = {}
    period_schema = obj({
        'year': {'type': 'integer', 'minimum': 2000, 'maximum': 9999},
        'month': {'type': 'integer', 'minimum': 1, 'maximum': 12},
        'name': {'type': 'string', 'maxLength': 50},
        'work_days': {'type': 'number', 'exclusiveMinimum': 0},
        'leave_deduction_rate': {'type': 'number', 'minimum': 0},
        'overtime_hour_rate': {'type': 'number', 'minimum': 0},
    }, ['year', 'month'])
    for name, route, permission, method, schema, target in [
        ('period_list', 'period_list', 'view_payroll', 'GET', obj({'page': ID, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}}), None),
        ('payslip_list', 'payslip_list', 'view_payroll', 'GET', obj({'period': ID, 'page': ID, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}}), None),
        ('period_create', 'period_create', 'manage_payroll', 'POST', period_schema, None),
        ('period_generate', 'period_generate', 'manage_payroll', 'POST', obj(), ('payroll', 'PayrollPeriod', 'period_id')),
        ('payslip_paid', 'payslip_paid', 'pay_payroll', 'POST', obj(), ('payroll', 'Payslip', 'payslip_id')),
    ]:
        item = {'name': 'payroll.' + name, 'label': dict(period_list='查询工资期间', payslip_list='查询工资单', period_create='新增工资期间', period_generate='生成工资单', payslip_paid='标记工资发放')[name],
                'route': 'payroll:' + route, 'permission': 'user.' + permission, 'method': method,
                'read': method == 'GET', 'encoding': 'form', 'schema': schema,
                'params': obj({target[2]: ID}, [target[2]]) if target else obj()}
        if target:
            item['target'] = target
        operations[item['name']] = item
    return operations


class NativeMCPRegistry:
    def __init__(self):
        self.operations = payroll_operations()
        self.operations['payroll.period_create'].update(
            target_model='payroll.PayrollPeriod', result_id='data.id')
        from apps.ai.services.native_inventory import OPERATIONS as inventory_operations, UNSUPPORTED_OPERATIONS as inventory_unsupported
        for name, item in inventory_operations.items():
            self.operations[name] = {"name": name, **item}
        for name, item in inventory_unsupported.items():
            self.operations[name] = {"name": name, "label": name, "unsupported": item["reason"], **item}
        from apps.ai.services.mcp_finance import OPERATIONS as finance_operations
        for item in finance_operations:
            self.operations[item["name"]] = {"encoding": "form", **item}
        from apps.ai.services.mcp_finance import EXCLUSIONS as finance_exclusions
        self.operations.update({name: {"name": name, "label": name, "unsupported": reason}
                                for name, reason in finance_exclusions.items()})
        from apps.ai.services.native_workflows import OPERATIONS as workflow_operations
        self.operations.update({name: {**item} for name, item in workflow_operations.items()})
        from apps.ai.services.native_collaboration import OPERATIONS as collaboration_operations, UNSUPPORTED_OPERATIONS as collaboration_unsupported
        for name, item in collaboration_operations.items():
            self.operations[name] = {"name": name, **item}
        self.operations.update({name: {"name": name, "label": name, "unsupported": reason}
                                for name, reason in collaboration_unsupported.items()})
        from apps.ai.services.native_system import OPERATIONS as system_operations
        self.operations.update({name: {"name": name, **item} for name, item in system_operations.items()})
        from apps.ai.services.native_customer import OPERATIONS as customer_operations
        self.operations.update({name: {"name": name, **item} for name, item in customer_operations.items()})
        from apps.ai.services.native_task_approval import OPERATIONS as task_approval_operations
        self.operations.update({name: {"name": name, **item} for name, item in task_approval_operations.items()})
        from apps.ai.services.native_contract import OPERATIONS as contract_operations
        self.operations.update({name: {"name": name, **item} for name, item in contract_operations.items()})
        from apps.ai.services.native_crm import OPERATIONS as crm_operations, UNSUPPORTED_OPERATIONS as crm_unsupported
        self.operations.update({name: {"name": name, **item} for name, item in crm_operations.items()})
        self.operations.update({name: {"name": name, "label": name, "unsupported": reason}
                                for name, reason in crm_unsupported.items()})
        from apps.ai.services.native_production import OPERATIONS as production_operations, UNSUPPORTED_OPERATIONS as production_unsupported
        self.operations.update({name: {"name": name, **item} for name, item in production_operations.items()})
        self.operations.update({name: {"name": name, "label": name,
                                       "unsupported": item.get('reason', item), **item}
                                for name, item in production_unsupported.items()})
        from apps.ai.services.native_message import OPERATIONS as message_operations
        self.operations.update({name: {"name": name, **item} for name, item in message_operations.items()
                                if name.split('.', 1)[0] == 'message'})
        from apps.ai.services.native_marketing import OPERATIONS as marketing_operations
        self.operations.update({name: {"name": name, **item} for name, item in marketing_operations.items()})
        self._bind_route_permissions()

    def _bind_route_permissions(self):
        """Use declared route permissions as the source of truth for native tools."""
        from apps.system.context_processors import route_permission_requirement

        audit_user = SimpleNamespace(
            is_authenticated=True, is_superuser=False, status=1, pk=None,
        )
        for name, item in self.operations.items():
            route = self._value(item, 'route')
            if not route or self._value(item, 'unsupported'):
                continue
            try:
                schema = self._input_schema(item)
                path_schema = schema.get('properties', {}).get('path', {})
                path_values = {}
                for key, field in path_schema.get('properties', {}).items():
                    field_type = field.get('type')
                    if field_type == 'string' or isinstance(field_type, list) and 'string' in field_type:
                        path_values[key] = '00000000-0000-0000-0000-000000000001' if field.get('format') == 'uuid' else 'mcp-audit'
                    else:
                        path_values[key] = field.get('const', 1)
                _, match = self._request(audit_user, item, {'path': path_values})
            except (KeyError, TypeError, ValueError, NoReverseMatch, Resolver404):
                continue

            declared = route_permission_requirement(match)
            # Campaign creation checks its action permission in addition to the
            # view permission; retain both checks in the native contract.
            if isinstance(declared, str) and name != 'marketing.campaign_create':
                item['permission'] = declared

    def get(self, name: str):
        try:
            return self.operations[name]
        except KeyError as exc:
            raise PermissionError("原生业务操作不在 MCP 白名单中") from exc

    def public_capabilities(self, user):
        from apps.ai.services.mcp_runtime import module_enabled

        capabilities = []
        for item in self.operations.values():
            name = self._value(item, "name")
            permission = self._value(item, "permission")
            module_name = name.split(".", 1)[0].split("_", 1)[0]
            if self._value(item, 'unsupported') or not self._has_permission(user, permission) or not module_enabled(module_name):
                continue
            write = not self._is_read(item)
            capabilities.append({
                "id": f"native.{name}", "resource": f"native:{name}",
                "module": module_name, "label": self._value(item, "label"),
                "intent_mode": "write" if write else "query",
                "execution_mode": "native_mcp", "operations": ["execute"],
                "permission_code": permission, "input_schema": self._input_schema(item),
                "external": self._value(item, "external", False),
            })
        return capabilities

    def schema(self, user, name):
        item = self.get(name)
        self._check(user, item)
        return {"name": self._value(item, "name"), "label": self._value(item, "label"),
                "method": self._value(item, "method"), "write": not self._is_read(item),
                "external": self._value(item, "external", False), "input_schema": self._input_schema(item)}

    @transaction.atomic
    def prepare(self, user, name, arguments):
        item = self.get(name)
        self._check(user, item)
        self._validate(arguments, self._input_schema(item))
        request, match = self._request(user, item, arguments)
        self._check_native_middleware(request, match.func, self._value(item, 'permission'))
        if self._is_read(item):
            return self.execute(user, item, arguments)
        change_set = []
        target_instance = None
        target = self._value(item, "target")
        if not target and self._value(item, "target_model"):
            model = self._value(item, "target_model")
            app_label, model_name = model.split(".", 1) if isinstance(model, str) else model
            target_key = self._value(item, "target_key")
            if not target_key or target_key == 'id':
                target_key = next(iter(self._value(item, 'path_keys', ())), None)
            if target_key:
                target = (app_label, model_name, target_key.split(".")[-1])
        if target:
            app_label, model_name, key = target
            target_id = (arguments.get("path") or {}).get(key) or (arguments.get("data") or {}).get(key)
            if target_id:
                model = apps.get_model(app_label, model_name)
                scope = self._value(item, 'queryset')
                queryset = scope(user) if scope else model._base_manager.all()
                if app_label == 'spider':
                    from apps.ai.services.permission_guard import user_has_permission
                    if not user_has_permission(user, 'spider.change_acquisitiontask'):
                        queryset = queryset.filter(created_by=user)
                target_instance = queryset.select_for_update().get(pk=target_id)
                snapshot = model._base_manager.values().get(pk=target_instance.pk)
                change_set.append({"app_label": app_label, "model_name": model_name,
                                   "object_pk": str(target_id), "change_type": "update",
                                   "before_snapshot": {key: snapshot.get(key) for key in (arguments.get('data') or {})},
                                   "after_snapshot": arguments.get('data') or {},
                                   "changed_fields": list((arguments.get("data") or {}).keys())})
        target_model = self._value(item, 'target_model')
        if not change_set and not target and target_model and self._value(item, 'result_id'):
            app_label, model_name = target_model.split('.', 1)
            data = arguments.get('data') or {}
            change_set.append({"app_label": app_label, "model_name": model_name,
                               "object_pk": "NEW", "change_type": "create",
                               "before_snapshot": {}, "after_snapshot": data,
                               "changed_fields": list(data)})
        if not change_set:
            raise ValueError('该操作缺少可确认的目标记录')
        if self._value(item, 'form_class'):
            form_instance = item['form_instance'](user, arguments) if item.get('form_instance') else target_instance
            self._validate_form(user, item, arguments, form_instance)
        context = {"execution_source": "native_mcp", "native_operation": self._value(item, "name"),
                   "requires_target": bool(target)}
        if change_set:
            from apps.ai.services.mcp_runtime import locked_record_version
            records = [{key: change[key] for key in ('app_label', 'model_name', 'object_pk')} |
                       {'relations': TARGET_RELATIONS.get(f"{change['app_label']}.{change['model_name']}", [])}
                       for change in change_set if change['object_pk'] != 'NEW']
            context["record_versions"] = [{**record, 'version': locked_record_version(record)} for record in records]
        label = self._value(item, "label")
        message = f"请确认{label}操作。" + ("该操作可能触发外部服务，确认后立即执行。" if self._value(item, "external", False) else "")
        return {"success": True, "requires_confirmation": True, 'intent_type': 'DATA_UPDATE',
            'data_type': f"native:{self._value(item, 'name')}", 'action': 'execute', "action_plan": {
            "resource": f"native:{self._value(item, 'name')}", "operation": "execute", "object_ids": [],
            "changes": arguments, "context": context,
        }, "change_set": change_set, "message": message,
            "components": [{"type": "table", "title": "操作预览", "columns": [
                {"key": key, "label": label} for key, label in [('field', '字段'), ('before', '变更前'), ('after', '变更后')]],
                "rows": [{'field': key, 'before': next((change['before_snapshot'].get(key, '') for change in change_set), ''),
                          'after': json.dumps(value, ensure_ascii=False, cls=DjangoJSONEncoder)}
                         for key, value in {**{'目标.' + key: value for key, value in (arguments.get('path') or {}).items()},
                                            **(arguments.get('data') or {})}.items()]}],
            "task": {"type": "business_handoff", "execution_mode": "native_mcp_preview",
                     "title": label, "module": self._value(item, "name").split(".", 1)[0],
                     "data_type": f"native:{self._value(item, 'name')}", "action": "execute",
                     "enabled": True, "resource_label": label, "action_label": "执行"},
            "confirmation": {"required": True, "message": message}}

    def execute(self, user, item_or_name, arguments=None):
        item = self.get(item_or_name) if isinstance(item_or_name, str) else item_or_name
        self._check(user, item)
        arguments = arguments or {}
        self._validate(arguments, self._input_schema(item))
        with transaction.atomic():
            return self._execute(user, item, arguments)

    def _execute(self, user, item, arguments):
        request, match = self._request(user, item, arguments)
        self._check_native_middleware(request, match.func, self._value(item, 'permission'))
        read = self._is_read(item)
        instance, model, target_id, target_snapshot_before = None, None, None, None
        if not read:
            target = item.get('target')
            if not target and item.get('target_model') and item.get('target_key'):
                app_label, model_name = item['target_model'].split('.', 1)
                target = (app_label, model_name, item['target_key'].split('.')[-1])
            if target:
                app_label, model_name, key = target
                target_id = (arguments.get('path') or {}).get(key) or (arguments.get('data') or {}).get(key)
                model = apps.get_model(app_label, model_name)
                queryset = item['queryset'](user) if item.get('queryset') else model._base_manager.all()
                from apps.ai.services.permission_guard import user_has_permission
                if app_label == 'spider' and not user_has_permission(user, 'spider.change_acquisitiontask'):
                    queryset = queryset.filter(created_by=user)
                instance = queryset.select_for_update().get(pk=target_id)
                target_snapshot_before = model._base_manager.values().get(pk=instance.pk)
            if item.get('form_class'):
                form_instance = item['form_instance'](user, arguments) if item.get('form_instance') else instance
                arguments = self._validate_form(user, item, arguments, form_instance, return_merged=True)
                request, match = self._request(user, item, arguments)
                self._check_native_middleware(request, match.func, self._value(item, 'permission'))
        response = match.func(request, *match.args, **match.kwargs)
        read_context = self._value(item, 'read_context')
        if self._is_read(item) and read_context and response.status_code == 200 and hasattr(response, 'context_data'):
            data = response.context_data[read_context['key']]
            fields = read_context['fields']
            def row(obj):
                return {key: getattr(obj, key) for key in fields}
            if hasattr(data, '_meta'):
                result = row(data)
            else:
                result = [row(obj) for obj in list(data)[:100]]
            paginator = response.context_data.get('paginator')
            return {'success': True, 'data': result, 'count': paginator.count if paginator else None,
                    'has_next': bool(response.context_data.get('page_obj') and response.context_data['page_obj'].has_next())}
        from rest_framework.response import Response as DRFResponse
        if isinstance(response, DRFResponse):
            response.render()
        if not isinstance(response, JsonResponse) and not getattr(response, "headers", {}).get("Content-Type", "").startswith("application/json"):
            if not read:
                transaction.set_rollback(True)
            return {"success": False, "message": "该原生接口未返回可供助手读取的 JSON 数据"}
        try:
            payload = json.loads(response.content.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError('原生接口响应必须是对象')
        except (AttributeError, ValueError):
            if not read:
                transaction.set_rollback(True)
            return {'success': False, 'message': '原生接口响应格式无效'}
        success = response.status_code < 400 and payload.get('success') is not False and payload.get("code", 0) in (0, 200)
        result = {"success": success, "data": payload, "message": payload.get('msg', payload.get('message', '操作成功' if success else '业务操作失败')), "status_code": response.status_code}
        if not read:
            if not success:
                transaction.set_rollback(True)
                return result
            if model is None and item.get('target_model'):
                model = apps.get_model(item['target_model'])
                try:
                    target_id = payload
                    for part in item['result_id'].split('.'):
                        target_id = target_id[part]
                    if isinstance(target_id, bool) or not isinstance(target_id, (int, str)) or not target_id:
                        target_id = None
                except (KeyError, TypeError):
                    target_id = None
            snapshot = model._base_manager.values().filter(pk=target_id).first() if model and target_id else None
            if not target_id or snapshot is None and target_snapshot_before is None:
                transaction.set_rollback(True)
                return {'success': False, 'message': '原生接口未返回有效的目标审计记录，操作已回滚'}
            # Audit submitted fields and safe lifecycle metadata, never entire file/credential records.
            fields = list(dict.fromkeys([*(arguments.get('data') or {}), *[
                key for key in ('id', 'code', 'name', 'title', 'status', 'check_status', 'is_active',
                                'is_deleted', 'delete_time', 'current_stage', 'stage_result', 'is_starred', 'parent_id',
                                'version_no', 'approval_status', 'accepted_at', 'submitted_at', 'approved_at')
                if key in (snapshot or target_snapshot_before or {})
                and (target_snapshot_before or {}).get(key) != (snapshot or {}).get(key)
            ]]))
            result['change_set'] = [{
                'app_label': model._meta.app_label, 'model_name': model.__name__, 'object_pk': str(target_id),
                'change_type': 'delete' if snapshot is None else ('update' if target_snapshot_before else 'create'),
                'before_snapshot': {key: (target_snapshot_before or {}).get(key) for key in fields},
                'after_snapshot': {key: snapshot.get(key) for key in fields} if snapshot is not None else {},
                'changed_fields': fields,
            }]
        return result

    @staticmethod
    def _validate_form(user, item, arguments, instance, return_merged=False):
        from django.forms.models import model_to_dict

        form_class = item['form_class']
        data = dict(arguments.get('data') or {})
        if instance is not None:
            data = {**model_to_dict(instance, fields=list(form_class.base_fields)), **data}
        data = {key: [getattr(obj, 'pk', obj) for obj in value] if isinstance(value, list) else value
                for key, value in data.items()}
        from django import forms
        form_data = {key: json.dumps(value, cls=DjangoJSONEncoder)
                     if isinstance(value, (dict, list)) and isinstance(form_class.base_fields.get(key), forms.JSONField)
                     else value for key, value in data.items()}
        form = form_class(data=form_data, instance=instance)
        if item.get('form_scope'):
            item['form_scope'](user, form)
        if not form.is_valid():
            raise ValueError('表单校验失败: ' + form.errors.as_json())
        # Preserve the submitted form representation, not cleaned FK objects.
        output = form_data if return_merged else (arguments.get('data') or {})
        return {**arguments, 'data': json.loads(json.dumps(output, cls=DjangoJSONEncoder))}

    def _request(self, user, item, arguments):
        path_values = arguments.get("path") or {}
        route = self._value(item, "route")
        defaults = self._value(item, "defaults", {})
        path_keys = self._value(item, "path_keys", ())
        kwargs = {key: path_values[key] for key in path_keys if key in path_values}
        kwargs.update({key: value for key, value in defaults.items() if key not in kwargs})
        kwargs.update({key: value for key, value in path_values.items() if key not in kwargs})
        path = reverse(route, kwargs=kwargs)
        request_factory = RequestFactory()
        query = arguments.get("query") or {}
        method = self._value(item, "method")
        if method == "GET":
            request = request_factory.get(path, data=query or arguments.get("data") or {})
        else:
            data = arguments.get("data") or {}
            if self._value(item, "encoding", "json") == "form" and method == "POST":
                request = request_factory.post(path, data={key: json.dumps(value, cls=DjangoJSONEncoder) if isinstance(value, dict) else ('' if value is None else value) for key, value in data.items()})
            else:
                request = request_factory.generic(method, path, data=json.dumps(data, cls=DjangoJSONEncoder), content_type="application/json")
        request.user = user
        request._dont_enforce_csrf_checks = True
        request.session = {}
        request._messages = FallbackStorage(request)
        request.META.setdefault("HTTP_HOST", "localhost")
        request.META["HTTP_X_REQUESTED_WITH"] = "XMLHttpRequest"
        request.get_host = lambda: "localhost"
        match = resolve(path)
        request.resolver_match = match
        return request, match

    @staticmethod
    def _value(item, key, default=None):
        return item.get(key, default) if isinstance(item, dict) else getattr(item, key, default)

    @classmethod
    def _is_read(cls, item):
        method = cls._value(item, "method", "GET")
        return cls._value(item, "read", not cls._value(item, "write", method != "GET"))

    @classmethod
    def _input_schema(cls, item):
        if isinstance(item, dict):
            empty = {"type": "object", "properties": {}, "additionalProperties": False}
            path_schema = item.get("path_schema", item.get("params", empty))
            path_properties = {key: value for key, value in path_schema.get("properties", {}).items()
                               if key not in item.get("defaults", {})}
            path_required = [key for key in path_schema.get("required", []) if key in path_properties]
            raw_schema = item.get("input_schema", item.get("schema", empty))
            read = cls._is_read(item)
            properties = {
                "data": raw_schema if not read else empty,
                "query": raw_schema if read else empty,
                "path": {"type": "object", "properties": path_properties, "required": path_required,
                         "additionalProperties": False},
            }
            required = [key for key, value in properties.items() if value.get('required')]
            return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}

    @staticmethod
    def _has_permission(user, permission):
        from apps.ai.services.permission_guard import user_has_permission

        return user_has_permission(user, permission)

    @classmethod
    def _check(cls, user, item):
        if cls._value(item, 'unsupported'):
            raise PermissionError(cls._value(item, 'unsupported'))
        if not cls._has_permission(user, cls._value(item, "permission")):
            raise PermissionError("当前登录用户没有该原生业务操作权限")
        from apps.ai.services.mcp_runtime import active_user, module_enabled
        module_name = cls._value(item, "name").split(".", 1)[0].split("_", 1)[0]
        if not active_user(user) or not module_enabled(module_name):
            raise PermissionError("当前用户不可用或业务模块已停用")

    @staticmethod
    def _check_native_middleware(request, view_func, required_permission=None):
        from apps.system.middleware.permission_middleware import PermissionMiddleware
        from apps.system.middleware.data_permission_middleware import DataPermissionMiddleware
        from apps.system.decorators.module_check import get_module_from_request

        path = request.path
        permission_middleware = PermissionMiddleware(lambda req: None)
        if required_permission:
            # The explicit MCP permission is the route permission for native
            # calls; legacy menu path inference is only supplementary when the
            # view itself declares a stricter permission.
            from apps.ai.services.permission_guard import user_has_permission
            if not user_has_permission(request.user, required_permission):
                raise PermissionError("原生接口权限校验未通过")
            declared = getattr(view_func, 'permission_required', None)
            if declared and not permission_middleware._has_permission(request, path):
                raise PermissionError("原生接口显式权限校验未通过")
        elif not permission_middleware._has_permission(request, path):
            raise PermissionError("原生接口权限校验未通过")
        module_info = get_module_from_request(request)
        if module_info is not None and not module_info.is_active:
            raise PermissionError("业务模块已停用")
        match = request.resolver_match
        result = DataPermissionMiddleware(lambda req: None).process_view(request, view_func, match.args, match.kwargs)
        if result is not None:
            raise PermissionError("原生接口数据权限校验未通过")

    @classmethod
    def _validate(cls, value, schema):
        from apps.ai.services.mcp_runtime import validate_input

        validate_input(value, schema)


native_mcp_registry = NativeMCPRegistry()
