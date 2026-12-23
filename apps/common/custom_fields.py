import ast
import re
from datetime import date, datetime
from decimal import Decimal, DecimalException, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, localcontext
from operator import add, sub, mul, truediv

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django import forms
from django.db import transaction
from django.db import models
from django.utils.dateparse import parse_date, parse_datetime

from apps.ai.services.permission_guard import user_has_permission
from apps.common.models import GenericCustomFieldDefinition, GenericCustomFieldRecord


BUSINESS_APPS = frozenset({
    'approval', 'contract', 'crm', 'customer', 'department', 'disk', 'enterprise',
    'finance', 'hrbp', 'inventory', 'marketing', 'message', 'oa', 'payroll',
    'personal', 'position', 'production', 'project', 'spider', 'supply_chain',
    'task', 'user', 'work',
})
EXCLUDED_MODELS = frozenset({
    ('user', 'admin'), ('ai', 'aimodelconfig'), ('system', 'systemconfiguration'),
})
SENSITIVE_FIELD_MARKERS = ('password', 'secret', 'api_key', 'private_key', 'credential', 'token')
FIELD_KEY = re.compile(r'^[a-z][a-z0-9_]{0,47}$')
FORMULA_OPERATORS = {'+': add, '-': sub, '*': mul, '/': truediv, '//': lambda a, b: a // b, '%': lambda a, b: a % b, '**': lambda a, b: a ** b}
FORMULA_FUNCTIONS = {'abs', 'round', 'min', 'max', 'ceil', 'floor'}
NUMERIC_FIELDS = (models.IntegerField, models.DecimalField, models.FloatField)
GLOBAL_REFERENCE_MODELS = frozenset({
    ('approval', 'approvaltype'), ('approval', 'approvalflow'),
    ('customer', 'customersource'), ('customer', 'customergrade'),
    ('customer', 'customerintent'), ('customer', 'customerfield'),
    ('customer', 'followfield'), ('customer', 'orderfield'),
    ('project', 'projectstage'), ('project', 'projectcategory'), ('project', 'worktype'),
})


def _model_key(model):
    return model._meta.app_label, model._meta.model_name


def _is_business_model(model):
    if (model._meta.app_label not in BUSINESS_APPS or model._meta.proxy or
            model._meta.abstract or model._meta.auto_created or not model._meta.managed):
        return False
    if _model_key(model) in EXCLUDED_MODELS:
        return False
    return not any(
        marker in field.name.lower()
        for field in model._meta.concrete_fields
        for marker in SENSITIVE_FIELD_MARKERS
    )


def _has_target_permission(user, model, action):
    if getattr(user, 'is_superuser', False):
        return True
    app_label, model_name = _model_key(model)
    codes = (f'{app_label}.{action}_{model_name}', f'user.{action}_{model_name}')
    return any(user_has_permission(user, code) for code in codes)


def available_models(user, *, require_change=False):
    if not getattr(user, 'is_authenticated', False):
        return []
    return sorted((model for model in apps.get_models()
                   if _is_business_model(model)
                   and _has_target_permission(user, model, 'view')
                   and (not require_change or _has_target_permission(user, model, 'change'))),
                  key=lambda model: (model._meta.app_label, model._meta.verbose_name))


def get_business_model(user, app_label, model_name, *, action='view'):
    try:
        model = apps.get_model(str(app_label), str(model_name))
    except (LookupError, ValueError):
        raise PermissionDenied('业务模块不可用') from None
    if (model is None or not _is_business_model(model) or
            not _has_target_permission(user, model, action)):
        raise PermissionDenied('没有该业务模块的字段权限')
    return model


def scoped_queryset(user, model):
    queryset = model._default_manager.all()
    app_label, model_name = _model_key(model)
    if getattr(user, 'is_superuser', False):
        return queryset
    if (app_label, model_name) == ('customer', 'customer'):
        from apps.customer.crm.permissions import customer_scope
        return customer_scope(user, queryset)
    if (app_label, model_name) == ('crm', 'lead'):
        from apps.customer.crm.permissions import lead_scope
        return lead_scope(user, queryset)
    if (app_label, model_name) == ('crm', 'opportunity'):
        from apps.customer.crm.permissions import opportunity_scope
        return opportunity_scope(user, queryset)
    if (app_label, model_name) == ('project', 'project'):
        from apps.project.ai_views import _get_accessible_projects
        return _get_accessible_projects(user).filter(pk__in=queryset.values('pk'))
    if (app_label, model_name) == ('project', 'task'):
        from apps.task.views import visible_tasks
        return visible_tasks(user).filter(pk__in=queryset.values('pk'))
    if (app_label, model_name) in {('project', 'projectdocument'), ('project', 'projectstep')}:
        from apps.project.ai_views import _get_accessible_projects
        return queryset.filter(project__in=_get_accessible_projects(user).values('pk'))
    if (app_label, model_name) == ('project', 'workhour'):
        from apps.task.views import visible_tasks
        return queryset.filter(task__in=visible_tasks(user).values('pk'))
    if (app_label, model_name) in GLOBAL_REFERENCE_MODELS:
        return queryset

    fields = {field.name for field in model._meta.get_fields()}
    attnames = {field.attname for field in model._meta.concrete_fields}
    if 'customer' in fields:
        from apps.customer.crm.permissions import customer_scope
        return queryset.filter(customer__in=customer_scope(user))
    for field in ('owner', 'user', 'created_by', 'creator', 'create_user'):
        attname = f'{field}_id'
        if attname in attnames:
            return queryset.filter(**{attname: user.pk})
    if 'belong_uid' in fields:
        return queryset.filter(belong_uid=user.pk)
    if 'department_id' in attnames or 'did' in attnames:
        from apps.customer.crm.permissions import authorized_department_ids
        department_ids = authorized_department_ids(user)
        name = 'department_id' if 'department_id' in attnames else 'did'
        return queryset.filter(**{f'{name}__in': department_ids}) if department_ids else queryset.none()
    return queryset.none()


def get_target(user, model, object_id, *, action='view'):
    if not _has_target_permission(user, model, action):
        raise PermissionDenied('没有该业务记录的操作权限')
    try:
        obj = scoped_queryset(user, model).get(pk=object_id)
    except (model.DoesNotExist, ValueError, TypeError):
        raise PermissionDenied('业务记录不存在或不在当前用户数据范围内') from None
    access_check = getattr(obj, 'can_user_access', None)
    if callable(access_check) and not access_check(user):
        raise PermissionDenied('业务记录不存在或不在当前用户数据范围内')
    return obj


def _validate_options(options):
    if not isinstance(options, list) or len(options) > 50:
        raise ValidationError({'options': '选项必须为最多50项的列表'})
    normalized, seen = [], set()
    for option in options:
        if not isinstance(option, dict):
            raise ValidationError({'options': '每个选项必须包含 value 和 label'})
        value, label = str(option.get('value') or '').strip(), str(option.get('label') or '').strip()
        if not value or not label or len(value) > 100 or len(label) > 100 or value in seen:
            raise ValidationError({'options': '选项值/名称不能为空、不得重复且长度不超过100'})
        normalized.append({'value': value, 'label': label})
        seen.add(value)
    return normalized


def formula_sources(model):
    native = [(f'model:{field.name}', str(field.verbose_name))
              for field in model._meta.concrete_fields
              if isinstance(field, NUMERIC_FIELDS) and not field.primary_key and not field.is_relation]
    custom = GenericCustomFieldDefinition.objects.filter(
        content_type=ContentType.objects.get_for_model(model),
        is_active=True, field_type__in=('integer', 'number'),
    ).values_list('key', 'name')
    return native + [(f'custom:{key}', name) for key, name in custom]


def _field_configuration(user, model, field_type, config):
    if not isinstance(config, dict):
        raise ValidationError('字段配置必须是对象')
    if field_type == 'relation':
        target = get_business_model(user, config.get('app_label'), config.get('model'))
        return dict(zip(('app_label', 'model'), _model_key(target)))
    if field_type == 'formula':
        sources = dict(formula_sources(model))
        expression = str(config.get('expression') or '').strip()
        if expression:
            if len(expression) > 500:
                raise ValidationError('计算表达式不能超过500个字符')
            try:
                tree = ast.parse(expression, mode='eval')
            except SyntaxError:
                raise ValidationError('计算表达式语法无效') from None
            allowed_names = {key.split(':', 1)[1] for key in sources}
            allowed_functions = FORMULA_FUNCTIONS
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id not in allowed_names | allowed_functions:
                    raise ValidationError(f'计算表达式包含未选择的字段：{node.id}')
                if isinstance(node, ast.Constant) and type(node.value) not in (int, float):
                    raise ValidationError('计算表达式只允许数字常量')
                if isinstance(node, ast.Call) and not isinstance(node.func, ast.Name):
                    raise ValidationError('计算表达式仅支持白名单函数')
                if isinstance(node, ast.Call) and node.func.id not in allowed_functions:
                    raise ValidationError('仅支持 abs、round、min、max、ceil、floor 函数')
                if not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult,
                                         ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd,
                                         ast.Name, ast.Load, ast.Constant, ast.Call, ast.IfExp, ast.Compare,
                                         ast.BoolOp, ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt, ast.LtE,
                                         ast.Gt, ast.GtE)):
                    raise ValidationError('计算表达式包含不支持的语法')
            return {'expression': expression}
        left, op, right = (str(config.get(key, '')) for key in ('left', 'operator', 'right'))
        if left not in sources or right not in sources or op not in FORMULA_OPERATORS:
            raise ValidationError('请选择当前模块的两个数值字段及一个运算符')
        return {'left': left, 'operator': op, 'right': right}
    return {}


def _computed_value(field, obj, values):
    config = field.configuration
    try:
        def operand(source):
            kind, name = source.split(':', 1)
            raw = values.get(name) if kind == 'custom' else getattr(obj, name, None)
            result = Decimal(str(raw))
            if not result.is_finite() or abs(result.adjusted()) > 100:
                raise InvalidOperation
            return result

        with localcontext() as context:
            context.prec = 28
            expression = config.get('expression')
            if expression:
                names = {key: operand(f'custom:{key}') for key in values}
                names.update({item.name: operand(f'model:{item.name}') for item in obj._meta.concrete_fields
                              if isinstance(item, NUMERIC_FIELDS) and not item.primary_key and not item.is_relation})
                tree = ast.parse(expression, mode='eval')

                def evaluate(node):
                    if isinstance(node, ast.Expression):
                        return evaluate(node.body)
                    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                        return Decimal(str(node.value))
                    if isinstance(node, ast.Name):
                        return names[node.id]
                    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
                        value = evaluate(node.operand)
                        return -value if isinstance(node.op, ast.USub) else value
                    if isinstance(node, ast.IfExp):
                        return evaluate(node.body) if evaluate(node.test) else evaluate(node.orelse)
                    if isinstance(node, ast.BoolOp):
                        if isinstance(node.op, ast.And):
                            for item in node.values:
                                if not bool(evaluate(item)):
                                    return False
                            return True
                        for item in node.values:
                            if bool(evaluate(item)):
                                return True
                        return False
                    if isinstance(node, ast.Compare):
                        left = evaluate(node.left)
                        comparators = []
                        for operator, right_node in zip(node.ops, node.comparators):
                            right = evaluate(right_node)
                            comparator = {
                                ast.Eq: lambda: left == right, ast.NotEq: lambda: left != right,
                                ast.Lt: lambda: left < right, ast.LtE: lambda: left <= right,
                                ast.Gt: lambda: left > right, ast.GtE: lambda: left >= right,
                            }.get(type(operator))
                            if comparator is None:
                                raise ValueError('unsupported comparison')
                            comparators.append(comparator())
                            left = right
                        return all(comparators)
                    if isinstance(node, ast.BinOp):
                        left, right = evaluate(node.left), evaluate(node.right)
                        operations = {ast.Add: add, ast.Sub: sub, ast.Mult: mul, ast.Div: truediv,
                                      ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b,
                                      ast.Pow: lambda a, b: a ** b}
                        operation = next((fn for kind, fn in operations.items() if isinstance(node.op, kind)), None)
                        if operation is None:
                            raise ValueError('unsupported operator')
                        return operation(left, right)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                        arguments = [evaluate(argument) for argument in node.args]
                        if node.keywords:
                            raise ValueError('keyword arguments are not supported')
                        if node.func.id == 'abs' and len(arguments) == 1:
                            return abs(arguments[0])
                        if node.func.id == 'round' and 1 <= len(arguments) <= 2:
                            return Decimal(str(round(arguments[0], int(arguments[1]))) if len(arguments) == 2 else str(round(arguments[0])))
                        if node.func.id == 'ceil' and len(arguments) == 1:
                            return Decimal(arguments[0].to_integral_value(rounding=ROUND_CEILING))
                        if node.func.id == 'floor' and len(arguments) == 1:
                            return Decimal(arguments[0].to_integral_value(rounding=ROUND_FLOOR))
                        if node.func.id in {'min', 'max'} and arguments:
                            return (min if node.func.id == 'min' else max)(arguments)
                    raise ValueError('unsupported expression node')

                result = evaluate(tree)
            else:
                result = FORMULA_OPERATORS[config['operator']](operand(config['left']), operand(config['right']))
            return format(result.normalize(), 'f')
    except (DecimalException, KeyError, TypeError, ValueError, SyntaxError, ZeroDivisionError, OverflowError, AttributeError):
        return ''


def save_definition(user, model, payload, field_id=None):
    if not _has_target_permission(user, model, 'change'):
        raise PermissionDenied('没有该业务模块的字段管理权限')
    name = str(payload.get('name') or '').strip()
    key = str(payload.get('key') or '').strip()
    field_type = str(payload.get('field_type') or 'text')
    if not name or len(name) > 80:
        raise ValidationError({'name': '字段名称必填且不超过80个字符'})
    if not FIELD_KEY.fullmatch(key):
        raise ValidationError({'key': '字段标识使用小写字母开头，仅包含小写字母、数字和下划线，最多48位'})
    if field_type not in dict(GenericCustomFieldDefinition.FIELD_TYPES):
        raise ValidationError({'field_type': '字段类型无效'})
    options = _validate_options(payload.get('options', []))
    if field_type == 'select' and not options:
        raise ValidationError({'options': '单选字段至少配置一个选项'})
    if field_type != 'select' and options:
        raise ValidationError({'options': '仅单选字段可以配置选项'})
    configuration = _field_configuration(user, model, field_type, payload.get('configuration', {}))
    content_type = ContentType.objects.get_for_model(model)
    if not field_id and GenericCustomFieldDefinition.objects.filter(content_type=content_type, key=key).exists():
        raise ValidationError({'key': '该字段标识已存在'})
    if not field_id and GenericCustomFieldDefinition.objects.filter(content_type=content_type).count() >= 100:
        raise ValidationError('每个业务模型最多配置100个自定义字段')
    with transaction.atomic():
        if field_id:
            definition = GenericCustomFieldDefinition.objects.select_for_update().filter(
                pk=field_id, content_type=content_type,
            ).first()
            if not definition:
                raise ValidationError({'field_id': '字段不存在'})
            if definition.key != key:
                raise ValidationError({'key': '字段标识创建后不可更改，以保护已有数据'})
            if definition.field_type != field_type:
                raise ValidationError('字段类型创建后不可更改')
            if field_type == 'relation' and definition.configuration != configuration:
                raise ValidationError('关联模块创建后不可更改，以免已有记录指向错误对象')
        else:
            definition = GenericCustomFieldDefinition(content_type=content_type, key=key, created_by=user)
        definition.name = name
        definition.field_type = field_type
        definition.options = options
        definition.configuration = configuration
        definition.is_required = field_type != 'formula' and _as_bool(payload.get('is_required', False))
        definition.is_list_display = _as_bool(payload.get('is_list_display', False))
        try:
            definition.sort_order = max(0, min(int(payload.get('sort_order') or 0), 9999))
        except (TypeError, ValueError):
            raise ValidationError({'sort_order': '排序必须为整数'}) from None
        definition.is_active = _as_bool(payload.get('is_active', True))
        definition.save()
        return definition


def _as_bool(value):
    if type(value) is bool:
        return value
    if isinstance(value, str):
        return value.strip().lower() in {'1', 'true', 'on', 'yes'}
    return value == 1


def validate_field_value(field, value):
    if value in (None, ''):
        if field.is_required:
            raise ValidationError({field.key: f'{field.name}为必填项'})
        return ''
    if field.field_type in {'text', 'textarea'}:
        value = str(value)
        limit = 500 if field.field_type == 'text' else 4000
        if len(value) > limit:
            raise ValidationError({field.key: f'{field.name}最多{limit}个字符'})
        return value
    if field.field_type in {'integer', 'number'}:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationError({field.key: f'{field.name}必须是数字'}) from None
        if not number.is_finite() or abs(number.adjusted()) > 100:
            raise ValidationError({field.key: f'{field.name}必须是有效范围内的有限数字'})
        if field.field_type == 'integer':
            if number != number.to_integral_value():
                raise ValidationError({field.key: f'{field.name}必须是整数'})
            return int(number)
        return format(number, 'f')
    if field.field_type == 'boolean':
        if value is True or (type(value) is int and value == 1) or (isinstance(value, str) and value.lower() in {'1', 'true', 'on', 'yes'}):
            return True
        if value is False or (type(value) is int and value == 0) or (isinstance(value, str) and value.lower() in {'0', 'false', 'off', 'no'}):
            return False
        raise ValidationError({field.key: f'{field.name}必须是是/否'})
    if field.field_type == 'date':
        parsed = value if isinstance(value, date) else parse_date(str(value))
        if not parsed:
            raise ValidationError({field.key: f'{field.name}日期格式无效'})
        return parsed.isoformat()
    if field.field_type == 'datetime':
        parsed = value if isinstance(value, datetime) else parse_datetime(str(value))
        if not parsed:
            raise ValidationError({field.key: f'{field.name}日期时间格式无效'})
        return parsed.isoformat()
    if field.field_type == 'select':
        selected = str(value)
        if selected not in {option['value'] for option in field.options}:
            raise ValidationError({field.key: f'{field.name}选项无效'})
        return selected
    raise ValidationError({field.key: '字段类型不支持'})


@transaction.atomic
def save_record_values(user, model, obj, submitted, *, action='change'):
    if not _has_target_permission(user, model, action):
        raise PermissionDenied('没有该业务记录的编辑权限')
    if action != 'add' and not scoped_queryset(user, model).filter(pk=obj.pk).exists():
        raise PermissionDenied('业务记录不存在或不在当前用户数据范围内')
    if action == 'add' and GenericCustomFieldRecord.objects.filter(
            content_type=ContentType.objects.get_for_model(model), object_id=str(obj.pk),
    ).exists():
        raise PermissionDenied('新增记录的扩展字段已经存在，请改用编辑权限')
    content_type = ContentType.objects.get_for_model(model)
    record = GenericCustomFieldRecord.objects.select_for_update().filter(
        content_type=content_type, object_id=str(obj.pk),
    ).first()
    is_new = record is None
    fields, values = preview_record_values(
        model, obj, submitted, user=user, record=record, lookup_existing=not is_new,
    )
    if is_new:
        record = GenericCustomFieldRecord(content_type=content_type, object_id=str(obj.pk))
    record.values = values
    record.updated_by = user
    if is_new:
        record.save()
    else:
        record.save(update_fields=['values', 'updated_by', 'updated_at'])
    return record


def preview_record_values(model, obj, submitted, *, user=None, record=None, lookup_existing=True):
    if not isinstance(submitted, dict):
        raise ValidationError('自定义字段值必须是对象')
    if len(submitted) > 100 or sum(len(str(value)) for value in submitted.values()) > 25000:
        raise ValidationError('自定义字段数量或内容超过单次提交上限')
    content_type = ContentType.objects.get_for_model(model)
    fields = list(GenericCustomFieldDefinition.objects.filter(
        content_type=content_type, is_active=True,
    ).order_by('sort_order', 'id'))
    known = {field.key for field in fields}
    if set(submitted) - known:
        raise ValidationError('包含当前模块未启用的自定义字段')
    if record is None and lookup_existing:
        record = GenericCustomFieldRecord.objects.filter(
            content_type=content_type, object_id=str(obj.pk),
        ).first()
    values = dict(record.values or {}) if record else {}
    for field in fields:
        if field.field_type == 'formula':
            if field.key in submitted:
                raise ValidationError({field.key: '计算字段不能手动写入'})
            continue
        if field.key in submitted:
            value = submitted[field.key]
            if field.field_type == 'relation' and value not in (None, ''):
                if not user or isinstance(value, bool) or not isinstance(value, (str, int)) or len(str(value)) > 100:
                    raise ValidationError({field.key: '关联记录无效'})
                target = get_business_model(user, field.configuration.get('app_label'), field.configuration.get('model'))
                values[field.key] = str(get_target(user, target, value).pk)
            else:
                values[field.key] = validate_field_value(field, value)
        elif field.is_required and values.get(field.key) in (None, ''):
            raise ValidationError({field.key: f'{field.name}为必填项'})
    return fields, values


def get_record_values(model, obj, *, include_inactive=False):
    content_type = ContentType.objects.get_for_model(model)
    record = GenericCustomFieldRecord.objects.filter(
        content_type=content_type, object_id=str(obj.pk),
    ).first()
    values = record.values if record and isinstance(record.values, dict) else {}
    queryset = GenericCustomFieldDefinition.objects.filter(content_type=content_type)
    if not include_inactive:
        queryset = queryset.filter(is_active=True)
    fields = list(queryset.order_by('sort_order', 'id'))
    operands = {field.key: values.get(field.key) for field in fields
                if field.is_active and field.field_type in ('integer', 'number')}
    return fields, {field.key: _computed_value(field, obj, operands) if field.field_type == 'formula'
                    else values.get(field.key, '') for field in fields}


def get_list_custom_field_data(user, model, objects):
    if not _is_business_model(model) or not _has_target_permission(user, model, 'view'):
        return [], {}
    definitions = list(GenericCustomFieldDefinition.objects.filter(
        content_type=ContentType.objects.get_for_model(model), is_active=True,
    ).order_by('sort_order', 'id'))
    fields = [field for field in definitions if field.is_list_display]
    numeric_keys = {field.key for field in definitions if field.field_type in ('integer', 'number')}
    objects = list(objects)
    if not fields or not objects:
        return fields, {}
    if not user.is_superuser:
        allowed = set(scoped_queryset(user, model).filter(pk__in=[obj.pk for obj in objects]).values_list('pk', flat=True))
        objects = [obj for obj in objects if obj.pk in allowed and (
            not callable(getattr(obj, 'can_user_access', None)) or obj.can_user_access(user)
        )]
    object_ids = [str(obj.pk) for obj in objects]
    values_by_id = {
        row['object_id']: row['values'] if isinstance(row['values'], dict) else {}
        for row in GenericCustomFieldRecord.objects.filter(
            content_type=ContentType.objects.get_for_model(model), object_id__in=object_ids,
        ).values('object_id', 'values')
    }
    relation_labels = {}
    for field in fields:
        if field.field_type == 'relation':
            ids = {values.get(field.key) for values in values_by_id.values()} - {None, ''}
            relation_labels[field.key] = related_record_labels(user, field, ids)
    rows = {}
    for obj in objects:
        object_id = str(obj.pk)
        values = values_by_id.get(object_id, {})
        operands = {key: values[key] for key in numeric_keys & values.keys()}
        rows[object_id] = {
            field.key: (_computed_value(field, obj, operands) if field.field_type == 'formula'
                        else relation_labels[field.key].get(values.get(field.key), '') if field.field_type == 'relation'
                        else values.get(field.key, ''))
            for field in fields
        }
    return fields, rows


def record_label(obj):
    for name in ('name', 'title', 'code', 'number', 'username', 'order_number'):
        value = obj.__dict__.get(name)
        if value not in (None, ''):
            return str(value)[:180]
    return f'{obj._meta.verbose_name} #{obj.pk}'


def related_record_labels(user, field, ids):
    if not user or not ids:
        return {}
    try:
        target = get_business_model(user, field.configuration.get('app_label'), field.configuration.get('model'))
        return {str(obj.pk): record_label(obj) for obj in scoped_queryset(user, target).filter(pk__in=ids)
                if not callable(getattr(obj, 'can_user_access', None)) or obj.can_user_access(user)}
    except (PermissionDenied, ValidationError, ValueError, TypeError, OverflowError):
        return {}


def public_record_values(user, fields, values):
    visible = dict(values)
    for field in fields:
        if field.field_type == 'relation' and visible.get(field.key):
            value = visible[field.key]
            if value not in related_record_labels(user, field, {value}):
                visible.pop(field.key)
    return visible


def add_custom_fields_to_form(form, model, obj=None, user=None, *, action='view'):
    """Expose active model extension fields in the shared create/edit form path."""
    if not _is_business_model(model):
        return []
    if user and not _has_target_permission(user, model, action):
        return []
    if obj and user and not scoped_queryset(user, model).filter(pk=obj.pk).exists():
        raise PermissionDenied('业务记录不存在或不在当前用户数据范围内')
    fields, values = get_record_values(model, obj) if obj else (
        list(GenericCustomFieldDefinition.objects.filter(
            content_type=ContentType.objects.get_for_model(model), is_active=True,
        ).order_by('sort_order', 'id')), {})
    included = []
    for field in fields:
        name = f'custom_field_{field.key}'
        initial = values.get(field.key, '')
        required = field.is_required
        if field.field_type == 'formula':
            form.fields[name] = forms.CharField(label=field.name, initial=initial, disabled=True, required=False)
        elif field.field_type == 'relation':
            labels = related_record_labels(user, field, {initial} if initial else set())
            if initial and initial not in labels:
                continue
            form.fields[name] = forms.CharField(
                label=field.name, max_length=100, required=required,
                initial=initial,
                help_text=labels.get(initial, '关联记录 ID'),
                widget=forms.TextInput(attrs={'class': 'layui-input'}),
            )
        elif field.field_type == 'textarea':
            form.fields[name] = forms.CharField(label=field.name, required=required,
                                                initial=initial, widget=forms.Textarea(attrs={'class': 'layui-textarea'}))
        elif field.field_type == 'integer':
            form.fields[name] = forms.IntegerField(label=field.name, required=required,
                                                   initial=initial or None)
        elif field.field_type == 'number':
            form.fields[name] = forms.DecimalField(label=field.name, required=required,
                                                   initial=initial or None)
        elif field.field_type == 'date':
            form.fields[name] = forms.DateField(label=field.name, required=required,
                                                initial=initial or None, widget=forms.DateInput(attrs={'type': 'date', 'class': 'layui-input'}))
        elif field.field_type == 'datetime':
            form.fields[name] = forms.DateTimeField(label=field.name, required=required,
                                                    initial=initial or None, widget=forms.DateTimeInput(attrs={'type': 'datetime-local', 'class': 'layui-input'}))
        elif field.field_type == 'boolean':
            form.fields[name] = forms.BooleanField(label=field.name, required=False, initial=bool(initial))
        elif field.field_type == 'select':
            form.fields[name] = forms.ChoiceField(
                label=field.name, required=required,
                widget=forms.Select(attrs={'class': 'layui-input'}),
                choices=[('', '---------'), *[(item['value'], item['label']) for item in field.options]],
                initial=initial,
            )
        else:
            form.fields[name] = forms.CharField(label=field.name, required=required,
                                                 initial=initial, max_length=500,
                                                 widget=forms.TextInput(attrs={'class': 'layui-input'}))
        if field.field_type in {'integer', 'number'}:
            form.fields[name].widget.attrs['class'] = 'layui-input'
        included.append(field)
    return included


def save_form_custom_field_values(user, model, obj, fields, cleaned_data, *, action='change'):
    submitted = {field.key: cleaned_data[f'custom_field_{field.key}'] for field in fields
                 if field.field_type != 'formula'}
    return save_record_values(user, model, obj, submitted, action=action)


def delete_definition(user, model, field_id):
    if not _has_target_permission(user, model, 'change'):
        raise PermissionDenied('没有该业务模块的字段管理权限')
    content_type = ContentType.objects.get_for_model(model)
    with transaction.atomic():
        definition = GenericCustomFieldDefinition.objects.select_for_update().get(
            pk=field_id, content_type=content_type,
        )
        pending = []
        records = GenericCustomFieldRecord.objects.select_for_update().filter(content_type=content_type)
        for record in records.iterator(chunk_size=500):
            values = dict(record.values or {})
            if definition.key in values:
                values.pop(definition.key)
                record.values = values
                pending.append(record)
                if len(pending) == 500:
                    GenericCustomFieldRecord.objects.bulk_update(pending, ['values'], batch_size=500)
                    pending.clear()
        if pending:
            GenericCustomFieldRecord.objects.bulk_update(pending, ['values'], batch_size=500)
        definition.delete()
