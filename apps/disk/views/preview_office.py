from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse, HttpResponse, FileResponse, Http404
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.utils import timezone
from django.conf import settings
from django.core import signing
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from ..models import DiskFile, DiskShare, DiskOperation
from ..utils.image_utils import ImageUtils
from ..constants import FileTypeConstants
from ..utils.archive_preview import ArchivePreviewHandler
from ..services import onlyoffice as onlyoffice_service
from ._shared import (
    BaseDiskView, add_no_cache_headers, resolve_onlyoffice_access,
    validate_file_path_security, get_preview_cache_key,
    get_preview_from_cache, set_preview_to_cache, invalidate_preview_cache,
    user_can_access_shared_file, get_client_ip,
)

import os
import json
import logging

logger = logging.getLogger('apps.disk.views')


class PreviewView(View):
    """统一预览页面视图"""

    def get(self, request):
        file_id = request.GET.get('file_id')
        file_name = request.GET.get('file_name')
        file_type = request.GET.get('file_type')
        share_code = request.GET.get('share_code')
        allow_copy = True
        allow_screenshot = True
        if share_code:
            share = DiskShare.objects.filter(share_code=share_code, is_active=True).first()
            if share:
                allow_copy = share.allow_copy
                allow_screenshot = share.allow_screenshot
        context = {
            'file_id': file_id, 'file_name': file_name, 'file_type': file_type,
            'share_code': share_code, 'allow_copy': allow_copy, 'allow_screenshot': allow_screenshot,
        }
        return render(request, 'disk/preview.html', context)


class OnlyOfficeEditorView(View):
    """ONLYOFFICE 编辑器壳页面。"""

    def get(self, request, file_id):
        disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
        try:
            access = resolve_onlyoffice_access(request, disk_file)
        except PermissionError:
            raise Http404('文件不存在或无权访问')
        config_url = reverse('disk:onlyoffice_config', args=[disk_file.id])
        if access['share_code']:
            config_url = f'{config_url}?share_code={access["share_code"]}'
        response = render(request, 'disk/onlyoffice_editor.html', {
            'disk_file': disk_file,
            'onlyoffice_enabled': onlyoffice_service.is_enabled(),
            'onlyoffice_config_url': config_url,
            'onlyoffice_editor_id': f'onlyoffice-editor-{disk_file.id}',
            'onlyoffice_api_script_url': onlyoffice_service.get_editor_api_script_url(request),
        })
        response['X-Frame-Options'] = 'SAMEORIGIN'
        return add_no_cache_headers(response)


class OnlyOfficeConfigView(View):
    """返回 ONLYOFFICE 编辑配置。"""

    def get(self, request, file_id):
        disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
        try:
            access = resolve_onlyoffice_access(request, disk_file)
        except PermissionError:
            return JsonResponse({'detail': 'forbidden'}, status=403)
        if not onlyoffice_service.is_enabled():
            return JsonResponse({'detail': 'ONLYOFFICE is disabled'}, status=503)
        acting_user = request.user if getattr(request.user, 'is_authenticated', False) else disk_file.owner
        payload = onlyoffice_service.build_editor_config(
            request, disk_file, user=acting_user,
            can_edit=access['can_edit'] and not getattr(request, 'deployment_read_only', False),
            share_code=access['share_code'], share=access['share'],
            allow_download=access['allow_download'], allow_copy=access['allow_copy'],
        )
        return JsonResponse(payload, json_dumps_params={'ensure_ascii': False})


class OnlyOfficeDocumentView(View):
    """向 ONLYOFFICE 返回受签名保护的文件流。"""

    def get(self, request, file_id):
        token = request.GET.get('token', '').strip()
        if not token:
            return JsonResponse({'code': 1, 'msg': '缺少访问令牌'}, status=403)
        try:
            payload = onlyoffice_service.load_signed_payload(token, onlyoffice_service.DOCUMENT_TOKEN_SALT)
        except signing.SignatureExpired:
            return JsonResponse({'code': 1, 'msg': '访问令牌已过期'}, status=403)
        except signing.BadSignature:
            return JsonResponse({'code': 1, 'msg': '访问令牌无效'}, status=403)
        if payload.get('action') != 'document' or int(payload.get('file_id', 0)) != file_id:
            return JsonResponse({'code': 1, 'msg': '访问令牌无效'}, status=403)
        disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
        share_code = (payload.get('share_code') or '').strip()
        if share_code:
            from .models import DiskShare
            share = get_object_or_404(DiskShare, share_code=share_code, is_active=True)
            if (
                share.is_expired() or
                not share.allow_preview or
                not share.contains_file(disk_file.id) or
                payload.get('share_version') != onlyoffice_service.get_share_version(share)
            ):
                return JsonResponse({'code': 1, 'msg': '分享不可预览'}, status=403)
        file_path = os.path.join(settings.MEDIA_ROOT, disk_file.file_path)
        is_valid, _ = validate_file_path_security(file_path, settings.MEDIA_ROOT)
        if not is_valid or not os.path.exists(file_path):
            raise Http404('文件不存在')
        response = FileResponse(open(file_path, 'rb'), as_attachment=False, filename=disk_file.original_name)
        if disk_file.mime_type:
            response['Content-Type'] = disk_file.mime_type
        response['X-Frame-Options'] = 'SAMEORIGIN'
        return response


@method_decorator(csrf_exempt, name='dispatch')
class OnlyOfficeCallbackView(View):
    """接收 ONLYOFFICE 保存回调。"""

    def post(self, request, file_id):
        token = request.GET.get('token', '').strip()
        if not token:
            return JsonResponse({'error': 1}, status=403)
        try:
            signed_payload = onlyoffice_service.load_signed_payload(token, onlyoffice_service.CALLBACK_TOKEN_SALT)
        except signing.SignatureExpired:
            return JsonResponse({'error': 1}, status=403)
        except signing.BadSignature:
            return JsonResponse({'error': 1}, status=403)
        if (
            signed_payload.get('action') != 'callback' or
            int(signed_payload.get('file_id', 0)) != file_id or
            not signed_payload.get('can_edit')
        ):
            return JsonResponse({'error': 1}, status=403)
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (TypeError, ValueError):
            return JsonResponse({'error': 1}, status=400)
        if not onlyoffice_service.validate_callback_token(request, payload):
            return JsonResponse({'error': 1}, status=403)
        status = payload.get('status')
        if not onlyoffice_service.should_persist_status(status):
            return JsonResponse({'error': 0})
        file_url = (payload.get('url') or '').strip()
        if not file_url:
            return JsonResponse({'error': 1}, status=400)
        disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
        try:
            content = onlyoffice_service.fetch_saved_document(file_url)
            storage_path = os.path.join(settings.MEDIA_ROOT, disk_file.file_path)
            os.makedirs(os.path.dirname(storage_path), exist_ok=True)
            with open(storage_path, 'wb') as handle:
                handle.write(content)
            disk_file.file_size = len(content)
            disk_file.save(update_fields=['file_size', 'update_time'])
            invalidate_preview_cache(disk_file.id)
            DiskOperation.objects.create(
                user=disk_file.owner, operation_type='overwrite', file=disk_file,
                description=f'ONLYOFFICE协同保存: {disk_file.name}',
                ip_address=get_client_ip(request),
                user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
            )
        except ValueError:
            return JsonResponse({'error': 1}, status=400)
        except Exception:
            logger.exception('ONLYOFFICE 回调保存失败: file_id=%s', file_id)
            return JsonResponse({'error': 1}, status=500)
        return JsonResponse({'error': 0})


class FilePreviewView(LoginRequiredMixin, View):
    """文件预览视图"""
    login_url = '/user/login/'
    PREVIEW_HANDLERS = None

    def __init__(self):
        super().__init__()
        if self.PREVIEW_HANDLERS is None:
            self.PREVIEW_HANDLERS = {
                'text': self._preview_text_file,
                'image': self._preview_image_file,
                'office': self._preview_office_file,
                'pdf': self._preview_pdf_file,
                'audio': self._preview_audio_file,
                'video': self._preview_video_file,
                'archive': self._preview_archive_file,
            }

    def get(self, request, file_id):
        try:
            file_obj = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
            if not self.has_permission(request.user, file_obj):
                return JsonResponse({'code': 1, 'msg': '没有权限访问文件'}, json_dumps_params={'ensure_ascii': False})
            file_obj.view_count += 1
            file_obj.preview_count += 1
            file_obj.last_preview_time = timezone.now()
            file_obj.save(update_fields=['view_count', 'preview_count', 'last_preview_time'])
            full_file_path = os.path.join(settings.MEDIA_ROOT, file_obj.file_path)
            is_valid, error_msg = validate_file_path_security(full_file_path, settings.MEDIA_ROOT)
            if not is_valid:
                logger.warning(f'路径安全验证失败: {file_id}, {error_msg}')
                return JsonResponse({'code': 1, 'msg': error_msg}, json_dumps_params={'ensure_ascii': False})
            if not os.path.exists(full_file_path):
                return JsonResponse({'code': 1, 'msg': '文件不存在'}, json_dumps_params={'ensure_ascii': False})
            cached_data = get_preview_from_cache(file_obj)
            if cached_data is not None:
                return JsonResponse({'code': 0, 'msg': 'success (from cache)', 'data': cached_data}, json_dumps_params={'ensure_ascii': False})
            preview_data = self._get_preview_content(file_obj, request)
            if preview_data:
                set_preview_to_cache(file_obj, preview_data)
                return JsonResponse({'code': 0, 'msg': 'success', 'data': preview_data}, json_dumps_params={'ensure_ascii': False})
            else:
                return JsonResponse({'code': 1, 'msg': '文件预览暂不支持此格式'}, json_dumps_params={'ensure_ascii': False})
        except FileNotFoundError:
            logger.error(f'文件不存在: {file_id}')
            return JsonResponse({'code': 1, 'msg': '文件不存在'}, json_dumps_params={'ensure_ascii': False})
        except PermissionError:
            logger.error(f'没有权限访问文件: {file_id}')
            return JsonResponse({'code': 1, 'msg': '没有权限访问文件'}, json_dumps_params={'ensure_ascii': False})
        except MemoryError:
            logger.error(f'文件过大导致内存不足: {file_id}')
            return JsonResponse({'code': 1, 'msg': '文件过大，无法在线预览，请下载后查看'}, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f'文件预览失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': f'文件预览失败: {str(e)}'}, json_dumps_params={'ensure_ascii': False})

    def has_permission(self, user, disk_file):
        return user_can_access_shared_file(user, disk_file)

    def _get_preview_content(self, file_obj, request):
        file_ext = file_obj.file_ext.lstrip('.').lower()
        file_type = FileTypeConstants.get_file_type(file_ext)
        handler = self.PREVIEW_HANDLERS.get(file_type)
        if handler:
            if file_type in ['text']:
                return handler(file_obj)
            else:
                return handler(file_obj, request)
        return None

    def _preview_text_file(self, file_obj):
        try:
            max_size = 5 * 1024 * 1024
            max_lines = 5000
            max_chars = 2000000
            full_file_path = os.path.join(settings.MEDIA_ROOT, file_obj.file_path)
            if not os.path.exists(full_file_path):
                return {'type': 'text', 'content': '文件不存在或无法访问', 'error': 'file_not_found', 'name': file_obj.name}
            if not os.path.isfile(full_file_path):
                return {'type': 'text', 'content': '路径不是有效的文件', 'error': 'not_a_file', 'name': file_obj.name}
            file_size = os.path.getsize(full_file_path)
            if file_size > max_size:
                return {'type': 'text', 'content': f'文件过大（{file_size}字节），请下载后查看', 'truncated': True, 'name': file_obj.name}
            content = None
            encoding_used = 'utf-8'
            line_count = 0
            char_count = 0
            for encoding in FileTypeConstants.TEXT_ENCODINGS:
                try:
                    content_lines = []
                    current_line_count = 0
                    current_char_count = 0
                    with open(full_file_path, 'r', encoding=encoding, errors='replace') as f:
                        for line in f:
                            line_length = len(line)
                            if current_char_count + line_length > max_chars:
                                remaining_chars = max_chars - current_char_count
                                line = line[:remaining_chars]
                                content_lines.append(line)
                                current_char_count = max_chars
                                current_line_count += 1
                                break
                            content_lines.append(line)
                            current_line_count += 1
                            current_char_count += line_length
                            if current_line_count >= max_lines:
                                break
                    if content_lines:
                        content = ''.join(content_lines)
                        line_count = current_line_count
                        char_count = current_char_count
                        encoding_used = encoding
                        if content.strip():
                            break
                except Exception:
                    continue
            if content is None or not content.strip():
                try:
                    with open(full_file_path, 'rb') as f:
                        raw_content = f.read(max_size)
                    if not raw_content:
                        return {'type': 'text', 'content': '[文件内容为空]', 'encoding': 'empty', 'name': file_obj.name}
                    if raw_content.startswith(b'\xef\xbb\xbf'):
                        content = raw_content[3:].decode('utf-8')
                        encoding_used = 'utf-8-bom'
                    elif raw_content.startswith(b'\xff\xfe'):
                        content = raw_content[2:].decode('utf-16le')
                        encoding_used = 'utf-16le-bom'
                    elif raw_content.startswith(b'\xfe\xff'):
                        content = raw_content[2:].decode('utf-16be')
                        encoding_used = 'utf-16be-bom'
                    else:
                        content = raw_content.decode('utf-8', errors='replace')
                        encoding_used = 'binary-fallback'
                except Exception:
                    content = '[无法读取文件内容]'
                    encoding_used = 'error'
            import re
            content = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', content)
            if not content.strip():
                content = '[文件内容为空或仅包含空白字符]'
            return {
                'type': 'text', 'content': content,
                'truncated': char_count >= max_chars or line_count >= max_lines,
                'encoding': encoding_used, 'name': file_obj.name,
                'file_ext': file_obj.file_ext, 'file_id': file_obj.id,
            }
        except PermissionError:
            return {'type': 'text', 'content': '没有权限读取文件', 'error': 'permission_denied', 'name': file_obj.name}
        except Exception as e:
            return {'type': 'text', 'content': f'读取文本文件失败: {str(e)}', 'error': 'read_error', 'name': file_obj.name}

    def _preview_image_file(self, file_obj, request):
        try:
            full_file_path = os.path.join(settings.MEDIA_ROOT, file_obj.file_path)
            if not os.path.exists(full_file_path):
                return {'type': 'image', 'content': '文件不存在', 'error': 'file_not_found', 'name': file_obj.name}
            thumbnail_url = None
            use_thumbnail = ImageUtils.should_use_thumbnail(file_obj.id, full_file_path)
            if use_thumbnail:
                thumbnail_url = request.build_absolute_uri(
                    reverse('disk:image_thumbnail', kwargs={'file_id': file_obj.id})) + '?size=medium'
            image_url = request.build_absolute_uri(reverse('disk:file_download', kwargs={'file_id': file_obj.id}))
            image_info = ImageUtils.get_image_info(full_file_path)
            return {
                'type': 'image', 'url': image_url, 'thumbnail_url': thumbnail_url,
                'use_thumbnail': use_thumbnail, 'name': file_obj.name,
                'file_id': file_obj.id, 'image_info': image_info,
            }
        except Exception as e:
            logger.error(f'图片文件预览失败: {str(e)}')
            return None

    def _preview_office_file(self, file_obj, request):
        try:
            return {
                'type': 'onlyoffice', 'name': file_obj.name, 'file_id': file_obj.id,
                'editor_url': onlyoffice_service.build_editor_page_url(request, file_obj),
                'download_url': request.build_absolute_uri(reverse('disk:file_download', kwargs={'file_id': file_obj.id})),
            }
        except Exception as e:
            logger.error(f'Office文件预览失败: {str(e)}')
            return {'type': 'error', 'message': f'Office文档预览失败: {str(e)}'}

    def _preview_pdf_file(self, file_obj, request):
        try:
            full_file_path = os.path.join(settings.MEDIA_ROOT, file_obj.file_path)
            if not os.path.exists(full_file_path):
                return {'type': 'error', 'message': 'PDF文件不存在'}
            file_url = request.build_absolute_uri(reverse('disk:file_download', kwargs={'file_id': file_obj.id}))
            return {'type': 'pdf', 'url': file_url, 'name': file_obj.name, 'file_id': file_obj.id}
        except Exception as e:
            logger.error(f'PDF文件预览失败: {str(e)}')
            return {'type': 'error', 'message': f'PDF文件预览失败: {str(e)}'}

    def _preview_audio_file(self, file_obj, request):
        try:
            audio_url = request.build_absolute_uri(reverse('disk:file_download', kwargs={'file_id': file_obj.id}))
            return {'type': 'audio', 'url': audio_url, 'name': file_obj.name}
        except Exception as e:
            logger.error(f'音频文件预览失败: {str(e)}')
            return None

    def _preview_video_file(self, file_obj, request):
        try:
            video_url = request.build_absolute_uri(reverse('disk:file_download', kwargs={'file_id': file_obj.id}))
            return {'type': 'video', 'url': video_url, 'name': file_obj.name}
        except Exception as e:
            logger.error(f'视频文件预览失败: {str(e)}')
            return None

    def _preview_archive_file(self, file_obj, request):
        try:
            full_file_path = os.path.join(settings.MEDIA_ROOT, file_obj.file_path)
            if not os.path.exists(full_file_path):
                return {'type': 'archive', 'content': '文件不存在', 'error': 'file_not_found', 'name': file_obj.name}
            file_ext = file_obj.file_ext.lower()
            if not ArchivePreviewHandler.can_preview(file_ext):
                return {'type': 'archive', 'content': '不支持该压缩包格式的预览', 'error': 'unsupported_format', 'name': file_obj.name}
            result = ArchivePreviewHandler.preview_archive(full_file_path, file_obj.name)
            result['file_id'] = file_obj.id
            return result
        except Exception as e:
            logger.error(f'压缩包预览失败: {str(e)}')
            return {'type': 'archive', 'content': f'压缩包预览失败: {str(e)}', 'error': 'preview_error', 'name': file_obj.name}


class ImageThumbnailView(LoginRequiredMixin, View):
    """图片缩略图视图"""
    login_url = '/user/login/'

    def get(self, request, file_id):
        try:
            size = request.GET.get('size', 'medium')
            if size not in ImageUtils.THUMBNAIL_SIZES:
                size = 'medium'
            disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
            if not self.has_permission(request.user, disk_file):
                return JsonResponse({'code': 1, 'msg': '没有权限查看此图片'}, json_dumps_params={'ensure_ascii': False})
            full_file_path = os.path.join(settings.MEDIA_ROOT, disk_file.file_path)
            is_valid, _ = validate_file_path_security(full_file_path, settings.MEDIA_ROOT)
            if not is_valid or not os.path.isfile(full_file_path):
                return JsonResponse({'code': 1, 'msg': '文件不存在'}, json_dumps_params={'ensure_ascii': False})
            try:
                thumbnail_data = ImageUtils.get_thumbnail(file_id, full_file_path, size)
                response = HttpResponse(thumbnail_data, content_type='image/jpeg')
                response['Content-Disposition'] = f'inline; filename="thumb_{size}_{disk_file.name}.jpg"'
                response['Cache-Control'] = 'private, no-store'
                return response
            except Exception as e:
                logger.error(f'生成缩略图失败: {str(e)}')
                return JsonResponse({'code': 1, 'msg': f'生成缩略图失败: {str(e)}'}, json_dumps_params={'ensure_ascii': False})
        except Http404:
            return JsonResponse({'code': 1, 'msg': '文件不存在'}, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            logger.error(f'缩略图获取失败: {str(e)}', exc_info=True)
            return JsonResponse({'code': 1, 'msg': f'获取缩略图失败: {str(e)}'}, json_dumps_params={'ensure_ascii': False})

    def has_permission(self, user, disk_file):
        return user_can_access_shared_file(user, disk_file)
