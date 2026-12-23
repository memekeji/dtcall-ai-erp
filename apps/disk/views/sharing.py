from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse, FileResponse, Http404
from django.views import View
from django.utils import timezone
from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from ..models import DiskFile, DiskFolder, DiskShare
from ._shared import (
    BaseDiskView, get_client_ip, build_share_download_url,
    validate_file_path_security,
)
from ..services import onlyoffice as onlyoffice_service

import os
import hashlib
import secrets
import logging
from datetime import timedelta

logger = logging.getLogger('apps.disk.views')


class FileShareCreateView(BaseDiskView):
    """创建文件分享视图"""

    def get(self, request):
        share_type = request.GET.get('type', 'file')
        item_id = request.GET.get('id', '')
        if not item_id or share_type not in ['file', 'folder']:
            return JsonResponse({'code': 1, 'msg': '参数错误'})
        item = self.get_share_item(request.user, share_type, item_id)
        share_filter = {'creator': request.user, 'share_type': share_type}
        if share_type == 'file':
            share_filter['file'] = item
        else:
            share_filter['folder'] = item
        existing_shares = DiskShare.objects.filter(**share_filter).order_by('-is_active', '-create_time')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'page' in request.GET:
            from apps.common.views_utils import get_pagination_params
            page, limit = get_pagination_params(request)
            fields = ('id', 'share_type', 'file_id', 'folder_id', 'expire_time', 'is_active',
                      'permission_type', 'allow_download', 'allow_preview', 'allow_copy',
                      'allow_screenshot', 'access_limit', 'access_count', 'download_limit', 'download_count')
            return JsonResponse({'code': 0, 'msg': 'success', 'count': existing_shares.count(),
                                 'data': list(existing_shares.values(*fields)[(page - 1) * limit:page * limit])})
        context = {'share_type': share_type, 'item_id': item_id, 'item': item, 'existing_shares': existing_shares}
        return render(request, 'disk/share_create.html', context)

    def post(self, request):
        try:
            share_id = request.POST.get('share_id')
            share_type = request.POST.get('type')
            item_id = request.POST.get('id')
            password = request.POST.get('password', '')
            expire_days = int(request.POST.get('expire_days', 7))
            permission_type = request.POST.get('permission_type', 'download')
            allow_download = request.POST.get('allow_download') == 'on'
            allow_preview = request.POST.get('allow_preview', 'on') == 'on'
            allow_copy = request.POST.get('allow_copy', 'on') == 'on'
            allow_screenshot = request.POST.get('allow_screenshot', 'on') == 'on'
            access_limit = int(request.POST.get('access_limit', 0))
            download_limit = int(request.POST.get('download_limit', 0))
            if not item_id or share_type not in ['file', 'folder']:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            item = self.get_share_item(request.user, share_type, item_id)
            if share_id:
                share = get_object_or_404(DiskShare, id=share_id, creator=request.user, share_type=share_type)
                if share.file_id != item.id and share.folder_id != item.id:
                    return JsonResponse({'code': 1, 'msg': '分享记录与当前项目不匹配'})
                action_msg = '分享更新成功'
            else:
                share = DiskShare(share_type=share_type, share_code=self.generate_share_code(), creator=request.user)
                if share_type == 'file':
                    share.file = item
                else:
                    share.folder = item
                action_msg = '分享创建成功'
            if share_id and request.POST.get('keep_expire_time') == '1':
                expire_time = share.expire_time
            else:
                expire_time = None
                if expire_days > 0:
                    expire_time = timezone.now() + timedelta(days=expire_days)
            if password:
                share.password = hashlib.sha256(password.encode()).hexdigest()
            elif not share_id or request.POST.get('keep_password') != '1':
                share.password = ''
            share.expire_time = expire_time
            share.permission_type = permission_type
            share.allow_download = allow_download
            share.allow_preview = allow_preview
            share.allow_copy = allow_copy
            share.allow_screenshot = allow_screenshot
            share.access_limit = access_limit
            share.download_limit = download_limit
            share.is_active = request.POST.get('is_active', 'on') == 'on'
            share.save()
            self.log_operation(request, 'share',
                               file=item if share_type == 'file' else None,
                               folder=item if share_type == 'folder' else None,
                               description=f'{action_msg}: {item.name}')
            share_url = request.build_absolute_uri(f'/disk/share/view/{share.share_code}/')
            return JsonResponse({
                'code': 0, 'msg': action_msg,
                'data': {
                    'share_id': share.id, 'share_code': share.share_code, 'share_url': share_url,
                    'password': password if password else '',
                    'expire_time': expire_time.strftime('%Y-%m-%d %H:%M') if expire_time else '永久有效',
                    'permission_type': permission_type,
                    'allow_download': allow_download, 'allow_preview': allow_preview,
                    'allow_copy': allow_copy, 'allow_screenshot': allow_screenshot,
                    'access_limit': access_limit, 'download_limit': download_limit,
                }
            })
        except Exception as e:
            logger.error(f'创建分享失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'创建失败: {str(e)}'})

    def generate_share_code(self):
        return secrets.token_urlsafe(16)

    def get_share_item(self, user, share_type, item_id):
        if share_type == 'file':
            return get_object_or_404(DiskFile, id=item_id, owner=user, delete_time__isnull=True)
        return get_object_or_404(DiskFolder, id=item_id, owner=user, delete_time__isnull=True)


class FileShareManageView(BaseDiskView):
    """管理外链分享记录"""

    def post(self, request):
        try:
            share_id = request.POST.get('share_id')
            action = request.POST.get('action')
            share = get_object_or_404(DiskShare, id=share_id, creator=request.user)
            if action == 'disable':
                share.is_active = False
                share.save(update_fields=['is_active', 'update_time'])
                return JsonResponse({'code': 0, 'msg': '分享已停用'})
            if action == 'enable':
                share.is_active = True
                share.save(update_fields=['is_active', 'update_time'])
                return JsonResponse({'code': 0, 'msg': '分享已启用'})
            if action == 'delete':
                share.delete()
                return JsonResponse({'code': 0, 'msg': '分享记录已删除'})
            return JsonResponse({'code': 1, 'msg': '未知操作'})
        except Exception as e:
            logger.error(f'管理分享失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})


class FileShareView(View):
    """查看分享文件视图"""

    def get(self, request, share_code):
        try:
            share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
            if share.is_expired():
                return render(request, 'disk/share_expired.html', {'share': share})
            client_ip = get_client_ip(request)
            if not share.can_access(client_ip):
                return render(request, 'disk/share_error.html', {'error': '访问次数已达上限'})
            if share.password and not request.session.get(f'share_auth_{share_code}'):
                return render(request, 'disk/share_password.html', {'share': share})
            share.record_access(client_ip)
            if share.share_type == 'file':
                item = share.file
                item_type = 'file'
            else:
                item = share.folder
                item_type = 'folder'
            context = {
                'share': share, 'item': item, 'item_type': item_type,
                'can_preview': share.can_preview(client_ip),
            }
            return render(request, 'disk/share_view.html', context)
        except Exception as e:
            logger.error(f'查看分享失败: {str(e)}')
            return render(request, 'disk/share_error.html', {'error': str(e)})

    def post(self, request, share_code):
        try:
            share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
            password = request.POST.get('password', '')
            input_password_hash = hashlib.sha256(password.encode()).hexdigest()
            if share.password == input_password_hash:
                request.session[f'share_auth_{share_code}'] = True
                return JsonResponse({'code': 0, 'msg': '验证成功'})
            else:
                return JsonResponse({'code': 1, 'msg': '密码错误'})
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'验证失败: {str(e)}'})


class SharePreviewView(View):
    """分享文件预览视图"""

    def get(self, request, file_id):
        try:
            share_code = request.GET.get('share_code')
            if not share_code:
                return JsonResponse({'code': 1, 'msg': '缺少分享码'})
            share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
            if share.is_expired():
                return JsonResponse({'code': 1, 'msg': '分享已过期'})
            client_ip = get_client_ip(request)
            if not share.can_access(client_ip):
                return JsonResponse({'code': 1, 'msg': '访问次数已达上限'})
            if not share.can_preview(client_ip):
                return JsonResponse({'code': 1, 'msg': '没有预览权限或访问次数已达上限'})
            if share.password and not request.session.get(f'share_auth_{share_code}'):
                return JsonResponse({'code': 2, 'msg': '请先验证密码', 'need_password': True})
            disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
            if not share.contains_file(disk_file.id):
                return JsonResponse({'code': 1, 'msg': '文件不属于此分享'})
            share.record_access(client_ip)
            share.record_preview()
            file_obj = disk_file
            full_file_path = os.path.join(settings.MEDIA_ROOT, file_obj.file_path)
            is_valid, error_msg = validate_file_path_security(full_file_path, settings.MEDIA_ROOT)
            if not is_valid:
                logger.warning(f'分享预览路径安全验证失败: {file_id}, {error_msg}')
                return JsonResponse({'code': 1, 'msg': error_msg}, json_dumps_params={'ensure_ascii': False})
            if not os.path.exists(full_file_path):
                return JsonResponse({'code': 1, 'msg': '文件不存在'}, json_dumps_params={'ensure_ascii': False})
            from .preview_office import FilePreviewView
            preview_view = FilePreviewView()
            preview_data = preview_view._get_preview_content(file_obj, request)
            if preview_data:
                share_file_url = build_share_download_url(request, share_code, file_obj.id, preview=True)
                preview_data['url'] = share_file_url
                preview_data['download_url'] = share_file_url
                if preview_data.get('type') == 'onlyoffice':
                    preview_data['editor_url'] = onlyoffice_service.build_editor_page_url(request, file_obj, share_code=share_code)
                if preview_data.get('thumbnail_url'):
                    preview_data['thumbnail_url'] = share_file_url
                    preview_data['use_thumbnail'] = False
                return JsonResponse({'code': 0, 'msg': 'success', 'data': preview_data}, json_dumps_params={'ensure_ascii': False})
            else:
                return JsonResponse({'code': 1, 'msg': '文件预览暂不支持此格式'}, json_dumps_params={'ensure_ascii': False})
        except Http404:
            return JsonResponse({'code': 1, 'msg': '分享或文件不存在'})
        except Exception as e:
            logger.error(f'分享预览失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': f'预览失败: {str(e)}'})


class ShareDownloadView(View):
    """分享下载视图"""

    def post(self, request):
        try:
            share_code = request.POST.get('share_code')
            file_id = request.POST.get('file_id')
            if not share_code or not file_id:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
            client_ip = get_client_ip(request)
            if not share.can_download(client_ip):
                return JsonResponse({'code': 1, 'msg': '没有下载权限或已达下载限制'})
            if share.password and not request.session.get(f'share_auth_{share_code}'):
                return JsonResponse({'code': 1, 'msg': '请先验证密码'})
            disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
            if not share.contains_file(disk_file.id):
                return JsonResponse({'code': 1, 'msg': '文件不属于此分享'})
            return JsonResponse({'code': 0, 'msg': '下载授权成功',
                                 'data': {'download_url': f'/disk/share/download/?share_code={share_code}&file_id={file_id}'}})
        except Exception as e:
            logger.error(f'分享下载失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'下载失败: {str(e)}'})

    def get(self, request):
        try:
            share_code = request.GET.get('share_code')
            file_id = request.GET.get('file_id')
            is_preview_request = request.GET.get('preview') == '1'
            if not share_code or not file_id:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
            client_ip = get_client_ip(request)
            if is_preview_request:
                if not share.can_preview(client_ip):
                    return JsonResponse({'code': 1, 'msg': '没有预览权限或访问次数已达上限'})
            elif not share.can_download(client_ip):
                return JsonResponse({'code': 1, 'msg': '没有下载权限或已达下载限制'})
            if share.password and not request.session.get(f'share_auth_{share_code}'):
                return JsonResponse({'code': 1, 'msg': '请先验证密码'})
            disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
            if not share.contains_file(disk_file.id):
                return JsonResponse({'code': 1, 'msg': '文件不属于此分享'})
            share.record_access(client_ip)
            file_path = os.path.join(settings.MEDIA_ROOT, disk_file.file_path)
            if not os.path.exists(file_path):
                return JsonResponse({'code': 1, 'msg': '文件不存在'})
            is_valid, error_msg = validate_file_path_security(file_path, settings.MEDIA_ROOT)
            if not is_valid:
                return JsonResponse({'code': 1, 'msg': error_msg})
            if not is_preview_request:
                share.record_download()
                disk_file.download_count += 1
                disk_file.save(update_fields=['download_count'])
            response = FileResponse(open(file_path, 'rb'), as_attachment=not is_preview_request, filename=disk_file.original_name)
            return response
        except Exception as e:
            logger.error(f'分享文件流下载失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'下载失败: {str(e)}'})

    def is_file_in_folder(self, file, folder):
        current_folder = file.folder
        while current_folder:
            if current_folder.id == folder.id:
                return True
            current_folder = current_folder.parent
        return False


@method_decorator(csrf_exempt, name='dispatch')
class ShareActionView(View):
    """记录外链分享中的复制和截图动作。"""

    ACTION_CONFIG = {
        'copy': ('allow_copy', 'record_copy', '复制'),
        'screenshot': ('allow_screenshot', 'record_screenshot', '截图'),
    }

    def post(self, request):
        try:
            share_code = request.POST.get('share_code', '').strip()
            action = request.POST.get('action', '').strip()
            if not share_code or action not in self.ACTION_CONFIG:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
            if share.is_expired():
                return JsonResponse({'code': 1, 'msg': '分享已过期'})
            if share.password and not request.session.get(f'share_auth_{share_code}'):
                return JsonResponse({'code': 2, 'msg': '请先验证密码', 'need_password': True})
            permission_field, record_method, action_label = self.ACTION_CONFIG[action]
            allowed = getattr(share, permission_field)
            getattr(share, record_method)(allowed=allowed)
            if allowed:
                return JsonResponse({'code': 0, 'msg': f'{action_label}记录成功'})
            return JsonResponse({'code': 1, 'msg': f'当前分享禁止{action_label}'})
        except Http404:
            return JsonResponse({'code': 1, 'msg': '分享不存在'})
        except Exception as e:
            logger.error(f'记录分享动作失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': f'记录失败: {str(e)}'})


class ShareFolderView(View):
    """分享文件夹内容视图"""

    def get(self, request):
        try:
            share_code = request.GET.get('share_code')
            folder_id = request.GET.get('folder_id', '')
            if not share_code:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
            if not share.can_access(get_client_ip(request)):
                return JsonResponse({'code': 1, 'msg': '没有访问权限'})
            if share.password and not request.session.get(f'share_auth_{share_code}'):
                return JsonResponse({'code': 1, 'msg': '请先验证密码'})
            if share.share_type != 'folder':
                return JsonResponse({'code': 1, 'msg': '此分享不是文件夹'})
            if folder_id:
                target_folder = get_object_or_404(DiskFolder, id=folder_id, delete_time__isnull=True)
                if not self.is_folder_in_share(target_folder, share.folder):
                    return JsonResponse({'code': 1, 'msg': '文件夹不在分享范围内'})
            else:
                target_folder = share.folder
            folders = DiskFolder.objects.filter(parent=target_folder, delete_time__isnull=True).order_by('name')
            files = DiskFile.objects.filter(folder=target_folder, delete_time__isnull=True).order_by('-update_time')
            folder_data = [{'id': f.id, 'name': f.name, 'update_time': f.update_time.strftime('%Y-%m-%d %H:%M')} for f in folders]
            file_data = [{'id': f.id, 'name': f.name, 'size': f.get_size_display(), 'file_type': f.file_type, 'update_time': f.update_time.strftime('%Y-%m-%d %H:%M')} for f in files]
            return JsonResponse({'code': 0, 'msg': 'success', 'data': {'folders': folder_data, 'files': file_data}})
        except Exception as e:
            logger.error(f'获取分享文件夹内容失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'获取失败: {str(e)}'})

    def is_folder_in_share(self, folder, share_folder):
        if folder.id == share_folder.id:
            return True
        current_folder = folder.parent
        while current_folder:
            if current_folder.id == share_folder.id:
                return True
            current_folder = current_folder.parent
        return False
