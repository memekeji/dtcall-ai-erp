import json

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.shortcuts import render
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin
import random
from datetime import datetime

from .business_context import BusinessContextError, get_business_context
from .custom_fields import record_label as _record_label

DAILY_QUOTES = [
    {"text": "每一发奋努力的背后，必有加倍的赏赐。", "author": "拿破仑·希尔"},
    {"text": "成功不是将来才有的，而是从决定去做的那一刻起，持续累积而成。", "author": "佚名"},
    {"text": "人生没有彩排，每一天都是现场直播。", "author": "佚名"},
    {"text": "与其临渊羡鱼，不如退而结网。", "author": "佚名"},
    {"text": "昨天的辉煌已过去，今天的奋斗更重要。", "author": "佚名"},
    {"text": "态度决定高度，细节决定成败。", "author": "佚名"},
    {"text": "不为失败找借口，只为成功找方法。", "author": "佚名"},
    {"text": "世界上只有一种英雄主义，就是在认清生活真相之后依然热爱生活。", "author": "罗曼·罗兰"},
    {"text": "人生的价值，并不是用时间，而是用深度去衡量的。", "author": "列夫·托尔斯泰"},
    {"text": "我唯一知道的就是我一无所知。", "author": "苏格拉底"},
    {"text": "成功的关键在于相信自己有成功的能力。", "author": "拿破仑·希尔"},
    {"text": "不要等待机会，而要创造机会。", "author": "佚名"},
    {"text": "你的时间有限，不要浪费于重复别人的生活。", "author": "乔布斯"},
    {"text": "即使是不成熟的尝试，也胜于胎死腹中的策略。", "author": "佚名"},
    {"text": "生活不是等待暴风雨过去，而是学会在雨中跳舞。", "author": "佚名"},
    {"text": "失败只有一种，那就是放弃。", "author": "佚名"},
    {"text": "当你停止尝试的时候，就是你失败的时候。", "author": "佚名"},
    {"text": "没有口水与汗水，就没有成功的泪水。", "author": "佚名"},
    {"text": "目标的坚定是性格中最必要的力量源泉之一。", "author": "佚名"},
    {"text": "人之所以能，是相信能。", "author": "佚名"},
]


class DailyQuoteView(View):
    def get(self, request):
        try:
            today = datetime.now().date()
            day_of_year = today.timetuple().tm_yday
            random.seed(day_of_year)
            quote = random.choice(DAILY_QUOTES)
            random.seed()

            return JsonResponse({
                'code': 0,
                'data': {
                    'text': quote['text'],
                    'author': quote['author']
                }
            })
        except Exception as e:
            return JsonResponse({
                'code': 1,
                'msg': str(e)
            })


class BusinessContextView(LoginRequiredMixin, View):
    """返回录入页面用于自动回填的可信业务关联快照。"""

    login_url = '/user/login/'

    def get(self, request):
        try:
            context = get_business_context(
                request.user,
                request.GET.get('source_type'),
                request.GET.get('source_id'),
            )
            return JsonResponse({'code': 0, 'data': context})
        except BusinessContextError as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)}, status=400)


CUSTOM_FIELD_MANAGEMENT_PERMISSION = 'user.manage_custom_fields'


def _custom_field_management_allowed(user):
    from apps.ai.services.permission_guard import user_has_permission
    return user_has_permission(user, CUSTOM_FIELD_MANAGEMENT_PERMISSION)


def _custom_field_json_error(exc):
    if isinstance(exc, PermissionDenied):
        return JsonResponse({'code': 403, 'msg': str(exc)}, status=403)
    if isinstance(exc, ValidationError):
        return JsonResponse({'code': 400, 'msg': exc.message_dict if hasattr(exc, 'message_dict') else exc.messages}, status=400)
    return JsonResponse({'code': 400, 'msg': '字段请求无效'}, status=400)


def _custom_field_model(user, params, action='view'):
    from apps.common.custom_fields import get_business_model
    return get_business_model(user, params.get('app_label'), params.get('model'), action=action)


def _custom_field_data(model, obj, user=None):
    from apps.common.custom_fields import get_record_values, related_record_labels
    fields, values = get_record_values(
        model, obj, include_inactive=bool(user and _custom_field_management_allowed(user)),
    )
    labels = {}
    unavailable = []
    for field in fields:
        value = values[field.key]
        if field.field_type == 'relation' and value:
            label = related_record_labels(user, field, {value}).get(value)
            if label:
                labels[field.key] = label
            else:
                values.pop(field.key)
                unavailable.append(field.key)
    return {'fields': [_serialize_definition(field) for field in fields],
            'values': values, 'labels': labels, 'unavailable': unavailable}


@login_required
def custom_field_workspace(request):
    if not _custom_field_management_allowed(request.user):
        return JsonResponse({'code': 403, 'msg': '没有通用自定义字段管理权限'}, status=403)
    from apps.common.custom_fields import available_models, scoped_queryset
    from apps.common.models import GenericCustomFieldDefinition

    models = available_models(request.user, require_change=True)
    selected = None
    records = []
    selected_record = None
    data = {'fields': [], 'values': {}}
    app_label = request.GET.get('app_label', '')
    model_name = request.GET.get('model', '')
    try:
        if app_label and model_name:
            selected = _custom_field_model(request.user, request.GET)
            queryset = scoped_queryset(request.user, selected)
            search = request.GET.get('search', '').strip()[:100]
            if search:
                from django.db.models import Q
                query = Q()
                for name in ('name', 'title', 'code', 'number', 'username', 'order_number'):
                    try:
                        selected._meta.get_field(name)
                    except Exception:
                        continue
                    query |= Q(**{f'{name}__icontains': search})
                if query:
                    queryset = queryset.filter(query)
            paginator = __import__('django.core.paginator', fromlist=['Paginator']).Paginator(
                queryset.order_by('-pk'), 25)
            page = paginator.get_page(request.GET.get('page', 1))
            records = [{'id': item.pk, 'label': _record_label(item)} for item in page.object_list]
            object_id = request.GET.get('object_id')
            if object_id:
                from apps.common.custom_fields import get_target
                selected_record = get_target(request.user, selected, object_id)
                data = _custom_field_data(selected, selected_record, request.user)
    except (PermissionDenied, ValidationError) as exc:
        return _custom_field_json_error(exc)
    return render(request, 'common/custom_fields.html', {
        'models': models,
        'selected_model': selected,
        'app_label': app_label,
        'model_name': model_name,
        'records': records,
        'selected_record': selected_record,
        'custom_field_data': data,
        'page_obj': page if selected else None,
        'search': request.GET.get('search', ''),
        'can_manage_definitions': True,
        'field_types': GenericCustomFieldDefinition.FIELD_TYPES,
    })


@login_required
def custom_field_api(request):
    try:
        params = request.GET
        if request.method == 'GET':
            action = params.get('action') or ''
            if action in {'models', 'relation_models'}:
                if not _custom_field_management_allowed(request.user):
                    raise PermissionDenied('没有通用自定义字段管理权限')
                from apps.common.custom_fields import available_models
                return JsonResponse({'code': 0, 'data': [{
                    'app_label': model._meta.app_label, 'model': model._meta.model_name,
                    'label': f'{model._meta.app_config.verbose_name} / {model._meta.verbose_name}',
                } for model in available_models(request.user, require_change=action == 'models')]})
            model = _custom_field_model(request.user, params)
            from apps.common.custom_fields import get_target, scoped_queryset
            if action == 'formula_sources':
                if not _custom_field_management_allowed(request.user):
                    raise PermissionDenied('没有字段定义管理权限')
                from apps.common.custom_fields import formula_sources
                return JsonResponse({'code': 0, 'data': formula_sources(model)})
            if action == 'records':
                queryset = scoped_queryset(request.user, model)
                term = params.get('q', '').strip()[:100]
                if term:
                    from django.db.models import Q
                    from django.db.models import CharField, TextField
                    query = Q()
                    for name in ('name', 'title', 'code', 'number', 'username', 'order_number'):
                        try:
                            field = model._meta.get_field(name)
                        except Exception:
                            continue
                        if isinstance(field, (CharField, TextField)):
                            query |= Q(**{f'{name}__icontains': term})
                    try:
                        pk = model._meta.pk.to_python(term)
                    except (ValidationError, ValueError, TypeError):
                        pass
                    else:
                        query |= Q(pk=pk)
                    queryset = queryset.filter(query) if query else queryset.none()
                from django.core.paginator import Paginator
                page = Paginator(queryset.order_by('-pk'), 50).get_page(params.get('page', 1))
                return JsonResponse({'code': 0, 'data': {
                    'items': [{'id': str(obj.pk), 'label': _record_label(obj)} for obj in page.object_list
                              if not callable(getattr(obj, 'can_user_access', None)) or obj.can_user_access(request.user)],
                    'page': page.number, 'page_count': page.paginator.num_pages,
                    'total': page.paginator.count,
                }})
            if action == 'fields':
                if params.get('object_id'):
                    from apps.common.custom_fields import get_target
                    fields = _custom_field_data(
                        model, get_target(request.user, model, params.get('object_id')), request.user,
                    )['fields']
                else:
                    if not _custom_field_management_allowed(request.user):
                        raise PermissionDenied('没有字段定义管理权限')
                    fields = _definition_data(model)
                return JsonResponse({'code': 0, 'data': fields})
            if action == 'values':
                obj = get_target(request.user, model, params.get('object_id'))
                return JsonResponse({'code': 0, 'data': _custom_field_data(model, obj, request.user)})
            raise ValidationError('查询类型无效')

        if request.method != 'POST':
            return JsonResponse({'code': 405, 'msg': '请求方法不支持'}, status=405)
        try:
            if len(request.body) > 25000:
                raise ValidationError('字段请求数据过大')
            payload = json.loads(request.body or '{}') if request.content_type == 'application/json' else request.POST.dict()
        except (ValueError, TypeError):
            raise ValidationError('请求数据格式无效') from None
        if not isinstance(payload, dict):
            raise ValidationError('请求数据格式无效')
        action = payload.get('action') or ''
        model = _custom_field_model(request.user, payload, action='change')
        from apps.common.custom_fields import (
            delete_definition, get_target, save_definition, save_record_values,
        )
        if action in {'create_definition', 'update_definition', 'delete_definition'} and not _custom_field_management_allowed(request.user):
            raise PermissionDenied('没有通用自定义字段管理权限')
        if action in {'create_definition', 'update_definition'}:
            definition = save_definition(
                request.user, model, payload,
                field_id=payload.get('field_id') if action == 'update_definition' else None,
            )
            return JsonResponse({'code': 0, 'msg': '字段已保存', 'data': {'id': definition.id}})
        if action == 'delete_definition':
            delete_definition(request.user, model, payload.get('field_id'))
            return JsonResponse({'code': 0, 'msg': '字段及其历史值已删除'})
        if action == 'save_values':
            obj = get_target(request.user, model, payload.get('object_id'), action='change')
            save_record_values(request.user, model, obj, payload.get('values') or {})
            return JsonResponse({'code': 0, 'msg': '自定义字段已保存'})
        raise ValidationError('操作类型无效')
    except (PermissionDenied, ValidationError) as exc:
        return _custom_field_json_error(exc)
    except (ValueError, TypeError, KeyError):
        return JsonResponse({'code': 400, 'msg': '字段请求参数无效'}, status=400)


def _serialize_definition(field):
    return {
        'id': field.id, 'key': field.key, 'name': field.name,
        'field_type': field.field_type, 'field_type_display': field.get_field_type_display(),
        'options': field.options, 'is_required': field.is_required,
        'is_active': field.is_active, 'is_list_display': field.is_list_display,
        'sort_order': field.sort_order, 'configuration': field.configuration,
    }


def _definition_data(model):
    from django.contrib.contenttypes.models import ContentType
    from apps.common.models import GenericCustomFieldDefinition
    return [_serialize_definition(field) for field in GenericCustomFieldDefinition.objects.filter(
        content_type=ContentType.objects.get_for_model(model)
    ).order_by('sort_order', 'id')]
