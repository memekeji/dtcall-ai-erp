from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.core.paginator import Paginator
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q
from datetime import datetime

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_PAGE_NUMBER = 100000


def _parse_positive_int(value, default, maximum=None):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    if value < 1:
        return default
    return min(value, maximum) if maximum else value


def normalize_page_size(value, default=DEFAULT_PAGE_SIZE):
    """Return a positive, bounded page size for list endpoints."""
    return _parse_positive_int(value, default, MAX_PAGE_SIZE)


def get_pagination_params(request, default_limit=DEFAULT_PAGE_SIZE, params=None):
    """Return bounded positive pagination values for table data requests."""
    params = params or request.GET
    return (
        _parse_positive_int(params.get('page'), 1, MAX_PAGE_NUMBER),
        normalize_page_size(params.get('limit'), default_limit),
    )


def get_base_context(model_class, title, list_url):
    return {
        'model_name': model_class._meta.verbose_name,
        'model_name_plural': model_class._meta.verbose_name_plural,
        'page_title': title,
        'list_url': list_url,
    }


def generic_list_view(
        request,
        model_class,
        template_name,
        search_fields=None,
        filter_fields=None,
        list_url=None,
        add_url=None,
        edit_url=None,
        delete_url=None):
    search = request.GET.get('search', '')
    objects = model_class.objects.all()

    if search and search_fields:
        q_objects = Q()
        for field in search_fields:
            q_objects |= Q(**{f"{field}__icontains": search})
        objects = objects.filter(q_objects)

    if filter_fields:
        for field, value in filter_fields.items():
            if value:
                objects = objects.filter(**{field: value})

    time_field = 'id'
    try:
        model_class._meta.get_field('create_time')
        time_field = 'create_time'
    except BaseException:
        try:
            model_class._meta.get_field('created_at')
            time_field = 'created_at'
        except BaseException:
            pass

    objects = objects.order_by(f'-{time_field}')

    page, limit = get_pagination_params(request)
    paginator = Paginator(objects, limit)
    page_obj = paginator.get_page(page)
    page_rows = list(page_obj.object_list)
    from apps.common.custom_fields import get_list_custom_field_data
    custom_fields, custom_values = get_list_custom_field_data(request.user, model_class, page_rows)
    custom_field_columns = [{'key': f'custom_{field.key}', 'title': field.name} for field in custom_fields]

    if request.headers.get(
            'X-Requested-With') == 'XMLHttpRequest' or 'page' in request.GET and 'limit' in request.GET:
        data = []
        for obj in page_rows:
            obj_dict = {'id': obj.id}

            if hasattr(obj, 'name'):
                obj_dict['name'] = obj.name
            if hasattr(obj, 'title'):
                obj_dict['title'] = obj.title
            if hasattr(obj, 'code'):
                obj_dict['code'] = obj.code
            if hasattr(obj, 'status'):
                obj_dict['status'] = obj.status
            if hasattr(obj, 'is_active'):
                obj_dict['is_active'] = obj.is_active

            if hasattr(obj, 'created_at'):
                obj_dict['created_at'] = obj.created_at.strftime(
                    '%Y-%m-%d %H:%M:%S')
            elif hasattr(obj, 'create_time'):
                if isinstance(obj.create_time, (datetime,)):
                    obj_dict['create_time'] = obj.create_time.strftime(
                        '%Y-%m-%d %H:%M:%S')

            obj_dict.update({f'custom_{key}': value for key, value in custom_values.get(str(obj.pk), {}).items()})

            data.append(obj_dict)

        return JsonResponse({
            'code': 0,
            'msg': '',
            'count': paginator.count,
            'data': data,
            'custom_fields': custom_field_columns,
        })

    context = {
        'page_obj': page_obj,
        'search': search,
        'model_name': model_class._meta.verbose_name,
        'model_name_plural': model_class._meta.verbose_name_plural,
        'page_title': f'{model_class._meta.verbose_name_plural}管理',
        'list_url': list_url or request.path,
        'add_url': add_url or f"{request.path.rstrip('/')}/add/",
        'edit_url': edit_url or f"{request.path.rstrip('/')}/{{id}}/edit/",
        'delete_url': delete_url or f"/delete/{model_class._meta.model_name}/{{id}}/",
        'list_custom_fields_json': DjangoJSONEncoder().encode(custom_field_columns),
    }

    return render(request, template_name, context)


def generic_form_view(
        request,
        model_class,
        form_class,
        template_name,
        success_url,
        pk=None):
    obj = None
    if pk:
        obj = get_object_or_404(model_class, pk=pk)

    if request.method == 'POST':
        form = form_class(request.POST, instance=obj)
        from apps.common.custom_fields import add_custom_fields_to_form
        custom_action = 'change' if obj else 'add'
        custom_fields = add_custom_fields_to_form(form, model_class, obj, request.user, action=custom_action)

        is_ajax = request.headers.get(
            'X-Requested-With') == 'XMLHttpRequest' or request.content_type == 'application/json'

        if form.is_valid():
            try:
                from django.db import transaction
                with transaction.atomic():
                    saved = form.save()
                    if custom_fields:
                        from apps.common.custom_fields import save_form_custom_field_values
                        save_form_custom_field_values(request.user, model_class, saved, custom_fields,
                                                      form.cleaned_data, action=custom_action)
                if not is_ajax:
                    return redirect(success_url)
                return JsonResponse(
                    {'code': 0, 'msg': f'{model_class._meta.verbose_name}保存成功！'},
                    json_dumps_params={'ensure_ascii': False})
            except Exception as e:
                return JsonResponse(
                    {'code': 1, 'msg': f'保存失败: {str(e)}'},
                    json_dumps_params={'ensure_ascii': False})
        else:
            if is_ajax:
                return JsonResponse(
                    {'code': 1, 'msg': '表单验证失败', 'errors': form.errors},
                    json_dumps_params={'ensure_ascii': False})
    else:
        form = form_class(instance=obj)
        from apps.common.custom_fields import add_custom_fields_to_form
        custom_fields = add_custom_fields_to_form(form, model_class, obj, request.user,
                                                  action='change' if obj else 'add')

    context = {
        'form': form,
        'object': obj,
        'page_title': f"{'编辑' if obj else '新增'}{model_class._meta.verbose_name}",
        'back_url': success_url,
        'custom_field_form_fields': [form[f'custom_field_{field.key}'] for field in custom_fields],
    }

    return render(request, template_name, context)


def generic_delete_item(request, model_map, model_name, pk):
    from django.http import JsonResponse

    if request.method == 'POST':
        model_class = model_map.get(model_name)
        if not model_class:
            return JsonResponse({'success': False, 'message': '无效的模型类型'})

        try:
            obj = get_object_or_404(model_class, pk=pk)
            obj.delete()
            return JsonResponse({'success': True, 'message': '删除成功'})
        except Exception as e:
            return JsonResponse(
                {'success': False, 'message': f'删除失败：{str(e)}'})

    return JsonResponse({'success': False, 'message': '无效的请求方法'})
