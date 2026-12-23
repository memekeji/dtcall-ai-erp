from django.shortcuts import get_object_or_404, redirect
from django.http import JsonResponse, Http404
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.utils import timezone
from django.conf import settings
from django.core.cache import cache
from django.core import signing
from ..models import DiskFile, DiskFolder, DiskShare, DiskOperation
from apps.user.models import Admin as User
from apps.department.models import Department

import os
import logging
import hashlib
from functools import wraps

logger = logging.getLogger('apps.disk.views')


def handle_preview_errors(default_msg='操作失败'):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(self, request, *args, **kwargs):
            try:
                return view_func(self, request, *args, **kwargs)
            except FileNotFoundError:
                logger.error(f'文件不存在: {kwargs.get("file_id", "unknown")}')
                return JsonResponse({'code': 1, 'msg': '文件不存在'}, json_dumps_params={'ensure_ascii': False})
            except PermissionError:
                logger.error('没有权限访问文件')
                return JsonResponse({'code': 1, 'msg': '没有权限访问文件'}, json_dumps_params={'ensure_ascii': False})
            except MemoryError:
                logger.error('文件过大导致内存不足')
                return JsonResponse({'code': 1, 'msg': '文件过大，无法在线预览，请下载后查看'}, json_dumps_params={'ensure_ascii': False})
            except Http404:
                return JsonResponse({'code': 1, 'msg': '资源不存在'}, json_dumps_params={'ensure_ascii': False})
            except TimeoutError as e:
                logger.error(f'操作超时: {str(e)}')
                return JsonResponse({'code': 1, 'msg': '操作超时，请稍后重试'}, json_dumps_params={'ensure_ascii': False})
            except Exception as e:
                logger.error(f'{default_msg}: {str(e)}', exc_info=True)
                return JsonResponse({'code': 1, 'msg': f'{default_msg}: {str(e)}'}, json_dumps_params={'ensure_ascii': False})
        return wrapper
    return decorator


def validate_file_path_security(file_path, media_root):
    try:
        real_path = os.path.realpath(file_path)
        real_media_root = os.path.realpath(media_root)
        try:
            within_media_root = os.path.commonpath([real_path, real_media_root]) == real_media_root
        except ValueError:
            within_media_root = False
        if not within_media_root:
            return False, '文件路径超出允许范围'
        if os.path.islink(file_path):
            return False, '不支持符号链接文件'
        return True, None
    except Exception as e:
        return False, f'路径验证失败: {str(e)}'


def build_share_download_url(request, share_code, file_id, preview=False):
    preview_param = '&preview=1' if preview else ''
    return request.build_absolute_uri(
        f'/disk/share/download/?share_code={share_code}&file_id={file_id}{preview_param}'
    )


def get_client_ip(request):
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR')


def get_user_department_id(user):
    return getattr(user, 'did', None) or getattr(user, 'department_id', None)


def normalize_permission_level(value, default=1):
    try:
        level = int(value)
    except (TypeError, ValueError):
        return default
    return level if level in {1, 2, 3} else default


def get_item_permission_level(item):
    return normalize_permission_level(getattr(item, 'permission_level', 1))


def get_user_shared_permission_level(user, item):
    if not user or not getattr(user, 'is_authenticated', False):
        return 1
    if getattr(item, 'owner_id', None) == user.id:
        return 3
    matched_levels = []
    user_dept_id = get_user_department_id(user)
    current = item
    while current:
        if getattr(current, 'is_public', False):
            matched_levels.append(1)
        if getattr(current, 'shared_users', None) and current.shared_users.filter(id=user.id).exists():
            matched_levels.append(get_item_permission_level(current))
        if (
            getattr(current, 'shared_departments', None) and
            user_dept_id and
            current.shared_departments.filter(id=user_dept_id).exists()
        ):
            matched_levels.append(get_item_permission_level(current))
        current = getattr(current, 'parent', None)
    return max(matched_levels) if matched_levels else 0


def add_no_cache_headers(response):
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'
    return response


def ensure_modern_disk_ui(request):
    if request.GET.get('_ui') == 'modern':
        return None
    query = request.GET.copy()
    query['_ui'] = 'modern'
    query['_v'] = '20260630'
    return redirect(f'{request.path}?{query.urlencode()}')


def get_permission_target_params(request):
    item_type = (
        request.GET.get('type')
        or request.GET.get('item_type')
        or request.POST.get('type')
        or request.POST.get('item_type')
    )
    item_id = (
        request.GET.get('id')
        or request.GET.get('item_id')
        or request.POST.get('id')
        or request.POST.get('item_id')
    )
    return item_type, item_id


def get_permission_target_item(request, item_type, item_id):
    if item_type == 'file':
        return get_object_or_404(DiskFile, id=item_id, owner=request.user, delete_time__isnull=True)
    if item_type == 'folder':
        return get_object_or_404(DiskFolder, id=item_id, owner=request.user, delete_time__isnull=True)
    raise Http404('参数错误')


def build_department_tree(departments, parent_id=0):
    tree = []
    for dept in departments:
        if dept.pid == parent_id:
            children = build_department_tree(departments, dept.id)
            tree.append({
                'id': dept.id,
                'title': dept.name,
                'name': dept.name,
                'spread': True,
                'children': children
            })
    return tree


def get_shared_source_labels(user, item):
    labels = []
    user_dept_id = get_user_department_id(user)
    if getattr(item, 'shared_users', None) and item.shared_users.filter(id=user.id).exists():
        labels.append('用户共享')
    if getattr(item, 'shared_departments', None) and user_dept_id and item.shared_departments.filter(id=user_dept_id).exists():
        labels.append('部门共享')
    if getattr(item, 'is_public', False):
        labels.append('公开可见')
    if not labels and getattr(item, 'folder_id', None):
        labels.append(f'继承自 {item.folder.name}')
    return ' / '.join(labels) if labels else '可访问'


def get_shared_source_detail(user, item):
    details = []
    user_dept_id = get_user_department_id(user)
    owner_name = ''
    if getattr(item, 'owner', None):
        owner_name = getattr(item.owner, 'name', '') or item.owner.username
        if item.owner_id != user.id:
            details.append(f'来源用户：{owner_name}')
    if getattr(item, 'shared_users', None) and item.shared_users.filter(id=user.id).exists():
        details.append('方式：直接共享')
    elif getattr(item, 'shared_departments', None) and user_dept_id:
        matched_department = item.shared_departments.filter(id=user_dept_id).first()
        if matched_department:
            details.append(f'方式：通过 {matched_department.name} 共享')
    elif getattr(item, 'is_public', False):
        details.append('方式：组织公开')
    elif getattr(item, 'folder_id', None):
        details.append(f'来源目录：{item.folder.name}')
    return ' / '.join(details) if details else '可访问'


def annotate_shared_items(user, items):
    for item in items:
        item.share_source_label = get_shared_source_labels(user, item)
        item.share_source_detail = get_shared_source_detail(user, item)
        item.owner_department = ''
        if getattr(item, 'owner', None) and getattr(item.owner, 'did', None):
            dept = Department.objects.filter(id=item.owner.did).first()
            if dept:
                item.owner_department = dept.name
        if getattr(item, 'owner', None):
            item.owner_department = item.owner_department or '无部门'
        if hasattr(item, 'shared_departments'):
            item.shared_departments_list = [dept.name for dept in item.shared_departments.all()]
    return items


def user_can_access_shared_folder(user, folder):
    return get_user_shared_permission_level(user, folder) > 0


def user_can_access_shared_file(user, disk_file):
    if disk_file.owner_id == user.id or disk_file.is_public:
        return True
    if get_user_shared_permission_level(user, disk_file) > 0:
        return True
    return bool(disk_file.folder and user_can_access_shared_folder(user, disk_file.folder))


def user_can_edit_shared_file(user, disk_file):
    if disk_file.owner_id == getattr(user, 'id', None):
        return True
    direct_level = get_user_shared_permission_level(user, disk_file)
    if direct_level >= 2:
        return True
    return bool(disk_file.folder and get_user_shared_permission_level(user, disk_file.folder) >= 2)


def filter_accessible_shared_folders(user, folders):
    folder_ids = [folder.id for folder in folders if user_can_access_shared_folder(user, folder)]
    return folders.filter(id__in=folder_ids)


def filter_accessible_shared_files(user, files):
    file_ids = [disk_file.id for disk_file in files if user_can_access_shared_file(user, disk_file)]
    return files.filter(id__in=file_ids)


def validate_share_preview_access(share, disk_file, request, *, strict_limit=True):
    if not share or not share.is_active or share.is_expired():
        raise PermissionError('分享不存在或已过期')
    if not share.contains_file(disk_file.id):
        raise PermissionError('文件不属于此分享')
    if strict_limit and not share.can_preview(get_client_ip(request)):
        raise PermissionError('没有预览权限或访问次数已达上限')
    if share.password and not request.session.get(f'share_auth_{share.share_code}'):
        raise PermissionError('请先验证密码')


def resolve_onlyoffice_access(request, disk_file, share_code=''):
    share_code = (share_code or request.GET.get('share_code') or request.POST.get('share_code') or '').strip()
    if share_code:
        share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
        validate_share_preview_access(share, disk_file, request)
        return {
            'share': share,
            'share_code': share.share_code,
            'can_edit': False,
            'allow_download': share.allow_download,
            'allow_copy': share.allow_copy,
        }
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated or not user_can_access_shared_file(user, disk_file):
        raise PermissionError('没有权限访问文件')
    return {
        'share': None,
        'share_code': '',
        'can_edit': user_can_edit_shared_file(user, disk_file),
        'allow_download': True,
        'allow_copy': True,
    }


def get_preview_cache_key(file_obj):
    update_marker = (file_obj.update_time.isoformat() if file_obj.update_time else '')
    version_seed = '|'.join([
        str(file_obj.id),
        update_marker,
        str(file_obj.file_size),
        file_obj.file_path or '',
        file_obj.file_ext or '',
        file_obj.original_name or '',
    ])
    version_hash = hashlib.md5(version_seed.encode('utf-8')).hexdigest()
    return f'disk_preview_{file_obj.id}_{version_hash}'


def get_preview_from_cache(file_obj):
    cache_key = get_preview_cache_key(file_obj)
    cached_data = cache.get(cache_key)
    if not isinstance(cached_data, dict):
        return cached_data
    preview_type = cached_data.get('type')
    is_legacy_office_payload = preview_type == 'office_enhanced'
    is_broken_onlyoffice_payload = (preview_type == 'onlyoffice' and not cached_data.get('editor_url'))
    if is_legacy_office_payload or is_broken_onlyoffice_payload:
        cache.delete(cache_key)
        logger.info('丢弃过期Office预览缓存: file_id=%s, preview_type=%s', file_obj.id, preview_type)
        return None
    return cached_data


def set_preview_to_cache(file_obj, data, timeout=3600):
    cache_key = get_preview_cache_key(file_obj)
    cache.set(cache_key, data, timeout)


def invalidate_preview_cache(file_id):
    pattern = f'disk_preview_{file_id}_*'
    try:
        cache_keys = cache.keys(pattern) if hasattr(cache, 'keys') else []
        for key in cache_keys:
            cache.delete(key)
    except Exception:
        pass


def _soft_delete_folder_recursive(folder):
    for disk_file in folder.files.filter(delete_time__isnull=True):
        disk_file.delete_time = timezone.now()
        disk_file.save(update_fields=['delete_time', 'update_time'])
    for child_folder in folder.children.filter(delete_time__isnull=True):
        _soft_delete_folder_recursive(child_folder)
    folder.delete_time = timezone.now()
    folder.save(update_fields=['delete_time', 'update_time'])


def _permanent_delete_folder_recursive(folder):
    for disk_file in folder.files.all():
        file_path = os.path.join(settings.MEDIA_ROOT, disk_file.file_path)
        if os.path.exists(file_path):
            os.remove(file_path)
        disk_file.delete()
    for child_folder in folder.children.all():
        _permanent_delete_folder_recursive(child_folder)
    folder.delete()


class BaseDiskView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def log_operation(self, request, operation_type, file=None, folder=None, description=''):
        try:
            DiskOperation.objects.create(
                user=request.user,
                operation_type=operation_type,
                file=file,
                folder=folder,
                description=description,
                ip_address=self.get_client_ip(request),
                user_agent=request.META.get('HTTP_USER_AGENT', '')[:500] if request.META.get('HTTP_USER_AGENT') else '')
        except Exception as e:
            logger.error(f'记录操作日志失败: {str(e)}')

    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip

    def validate_path_security(self, file_path):
        media_root = os.path.abspath(settings.MEDIA_ROOT)
        full_path = os.path.abspath(os.path.join(media_root, file_path))
        try:
            within_media_root = os.path.commonpath([full_path, media_root]) == media_root
        except ValueError:
            within_media_root = False
        if not within_media_root:
            return False
        if not os.path.exists(full_path):
            return False
        return True
