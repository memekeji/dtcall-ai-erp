from django.shortcuts import get_object_or_404
from django.http import JsonResponse, FileResponse
from django.utils import timezone
from django.conf import settings
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from ..models import DiskFile, DiskFolder
from ..models import DiskOperation
from ._shared import (
    BaseDiskView, user_can_access_shared_file,
    _soft_delete_folder_recursive, _permanent_delete_folder_recursive,
    invalidate_preview_cache,
)
from apps.department.models import Department

import os
import uuid
import logging

logger = logging.getLogger('apps.disk.views')


class FileStarToggleView(BaseDiskView):
    def post(self, request, file_id):
        try:
            disk_file = get_object_or_404(DiskFile, id=file_id, owner=request.user, delete_time__isnull=True)
            disk_file.is_starred = not disk_file.is_starred
            disk_file.save()
            action = '收藏' if disk_file.is_starred else '取消收藏'
            op_type = 'star' if disk_file.is_starred else 'unstar'
            self.log_operation(request, op_type, file=disk_file, description=f'{action}文件: {disk_file.name}')
            return JsonResponse({'code': 0, 'msg': f'{action}成功', 'data': {'is_starred': disk_file.is_starred}})
        except Exception as e:
            logger.error(f'切换收藏状态失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'操作失败: {str(e)}'})


class FileUploadView(BaseDiskView):
    def get(self, request):
        if '/upload/check/' in request.path:
            folder_id = request.GET.get('folder_id', '')
            file_name = request.GET.get('file_name', '')
            if not file_name:
                return JsonResponse({'code': 1, 'msg': '文件名不能为空'})
            target_folder = None
            if folder_id:
                target_folder = get_object_or_404(DiskFolder, id=folder_id, owner=request.user)
            existing_file = DiskFile.objects.filter(
                name=file_name, folder=target_folder, owner=request.user, delete_time__isnull=True
            ).first()
            if existing_file:
                return JsonResponse({'code': 0, 'msg': '文件已存在', 'data': {
                    'exists': True, 'file_id': existing_file.id, 'file_name': existing_file.name,
                    'file_size': existing_file.file_size, 'file_size_display': existing_file.get_size_display(),
                    'file_type': existing_file.file_type,
                }})
            else:
                return JsonResponse({'code': 0, 'msg': '文件不存在', 'data': {'exists': False}})
        else:
            from django.shortcuts import render
            return render(request, 'disk/upload.html')

    def post(self, request):
        try:
            folder_id = request.POST.get('folder_id', '')
            uploaded_file = request.FILES.get('file')
            action = request.POST.get('action', 'upload')
            file_id = request.POST.get('file_id', '')
            if not uploaded_file:
                return JsonResponse({'code': 1, 'msg': '没有选择文件'})
            max_file_size = 500 * 1024 * 1024
            if uploaded_file.size > max_file_size:
                return JsonResponse({'code': 1, 'msg': f'文件大小不能超过{max_file_size // (1024*1024)}MB'})
            target_folder = None
            if folder_id:
                target_folder = get_object_or_404(DiskFolder, id=folder_id, owner=request.user)
            if action == 'overwrite' and file_id:
                existing_file = get_object_or_404(DiskFile, id=file_id, owner=request.user, delete_time__isnull=True)
                old_path = os.path.join(settings.MEDIA_ROOT, existing_file.file_path)
                if os.path.exists(old_path):
                    os.remove(old_path)
                file_ext = os.path.splitext(uploaded_file.name)[1]
                unique_filename = f"{uuid.uuid4().hex}{file_ext}"
                upload_dir = f'disk/{request.user.id}'
                full_upload_dir = os.path.join(settings.MEDIA_ROOT, upload_dir)
                if not os.path.exists(full_upload_dir):
                    os.makedirs(full_upload_dir)
                file_path = os.path.join(upload_dir, unique_filename)
                saved_path = default_storage.save(file_path, ContentFile(uploaded_file.read()))
                existing_file.file_path = saved_path
                existing_file.file_size = uploaded_file.size
                existing_file.update_time = timezone.now()
                existing_file.save()
                self.log_operation(request, 'overwrite', file=existing_file, description=f'覆盖文件: {uploaded_file.name}')
                return JsonResponse({'code': 0, 'msg': '文件覆盖成功', 'data': {
                    'id': existing_file.id, 'name': existing_file.name,
                    'size': existing_file.get_size_display(), 'type': existing_file.file_type,
                }})
            if action == 'rename':
                base_name, file_ext = os.path.splitext(uploaded_file.name)
                counter = 1
                new_file_name = uploaded_file.name
                while DiskFile.objects.filter(
                    name=new_file_name, folder=target_folder, owner=request.user, delete_time__isnull=True
                ).exists():
                    new_file_name = f"{base_name}({counter}){file_ext}"
                    counter += 1
            else:
                existing_file = DiskFile.objects.filter(
                    name=uploaded_file.name, folder=target_folder, owner=request.user, delete_time__isnull=True
                ).first()
                if existing_file:
                    return JsonResponse({'code': 2, 'msg': '文件已存在', 'data': {
                        'file_id': existing_file.id, 'file_name': existing_file.name,
                    }})
                new_file_name = uploaded_file.name
            file_ext = os.path.splitext(new_file_name)[1]
            unique_filename = f"{uuid.uuid4().hex}{file_ext}"
            upload_dir = f'disk/{request.user.id}'
            full_upload_dir = os.path.join(settings.MEDIA_ROOT, upload_dir)
            if not os.path.exists(full_upload_dir):
                os.makedirs(full_upload_dir)
            file_path = os.path.join(upload_dir, unique_filename)
            saved_path = default_storage.save(file_path, ContentFile(uploaded_file.read()))
            user_department = None
            if hasattr(request.user, 'did') and request.user.did > 0:
                try:
                    user_department = Department.objects.get(id=request.user.did)
                except Department.DoesNotExist:
                    pass
            disk_file = DiskFile.objects.create(
                name=new_file_name, original_name=uploaded_file.name,
                file_path=saved_path, file_size=uploaded_file.size,
                folder=target_folder, owner=request.user, department=user_department,
            )
            self.log_operation(request, 'upload', file=disk_file, description=f'上传文件: {new_file_name}')
            return JsonResponse({'code': 0, 'msg': '文件上传成功', 'data': {
                'id': disk_file.id, 'name': disk_file.name,
                'size': disk_file.get_size_display(), 'type': disk_file.file_type,
            }})
        except Exception as e:
            logger.error(f'文件上传失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'上传失败: {str(e)}'})


class FileDownloadView(BaseDiskView):
    PREVIEWABLE_TYPES = {
        '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
        '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.svg',
    }

    def get(self, request, file_id):
        try:
            disk_file = get_object_or_404(DiskFile, id=file_id, delete_time__isnull=True)
            if not self.has_permission(request.user, disk_file):
                return JsonResponse({'code': 1, 'msg': '没有权限下载此文件'})
            file_path = os.path.join(settings.MEDIA_ROOT, disk_file.file_path)
            if not os.path.exists(file_path):
                return JsonResponse({'code': 1, 'msg': '文件不存在'})
            if not self.validate_path_security(disk_file.file_path):
                return JsonResponse({'code': 1, 'msg': '文件路径无效'})
            disk_file.download_count += 1
            disk_file.save(update_fields=['download_count'])
            self.log_operation(request, 'download', file=disk_file, description=f'下载文件: {disk_file.name}')
            file_ext = disk_file.file_ext.lower()
            is_previewable = file_ext in self.PREVIEWABLE_TYPES
            response = FileResponse(open(file_path, 'rb'), as_attachment=not is_previewable, filename=disk_file.original_name)
            if is_previewable:
                content_types = {
                    '.pdf': 'application/pdf', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                    '.png': 'image/png', '.gif': 'image/gif', '.webp': 'image/webp',
                    '.bmp': 'image/bmp', '.svg': 'image/svg+xml',
                    '.doc': 'application/msword',
                    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                    '.xls': 'application/vnd.ms-excel',
                    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    '.ppt': 'application/vnd.ms-powerpoint',
                    '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
                }
                response['Content-Type'] = content_types.get(file_ext, 'application/octet-stream')
            if file_ext != '.pdf':
                response['X-Frame-Options'] = 'SAMEORIGIN'
            else:
                response['Content-Disposition'] = 'inline; filename="' + disk_file.original_name + '"'
            return response
        except Exception as e:
            logger.error(f'文件下载失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'下载失败: {str(e)}'})

    def has_permission(self, user, disk_file):
        return user_can_access_shared_file(user, disk_file)


class FolderCreateView(BaseDiskView):
    def post(self, request):
        try:
            folder_name = request.POST.get('name', '').strip()
            parent_id = request.POST.get('parent_id', '')
            if not folder_name:
                return JsonResponse({'code': 1, 'msg': '文件夹名称不能为空'})
            if len(folder_name) > 200:
                return JsonResponse({'code': 1, 'msg': '文件夹名称不能超过200个字符'})
            parent_folder = None
            if parent_id:
                parent_folder = get_object_or_404(DiskFolder, id=parent_id, owner=request.user, delete_time__isnull=True)
            if DiskFolder.objects.filter(owner=request.user, parent=parent_folder, name=folder_name, delete_time__isnull=True).exists():
                return JsonResponse({'code': 1, 'msg': '文件夹名称已存在'})
            folder = DiskFolder.objects.create(
                name=folder_name, parent=parent_folder, owner=request.user,
                department_id=getattr(request.user, 'did', None) if hasattr(request.user, 'did') else None,
            )
            self.log_operation(request, 'create', folder=folder, description=f'创建文件夹: {folder_name}')
            return JsonResponse({'code': 0, 'msg': '文件夹创建成功', 'data': {'id': folder.id, 'name': folder.name}})
        except Exception as e:
            logger.error(f'创建文件夹失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'创建失败: {str(e)}'})


class FolderRenameView(BaseDiskView):
    def post(self, request, folder_id):
        try:
            new_name = request.POST.get('name', '').strip()
            if not new_name:
                return JsonResponse({'code': 1, 'msg': '文件夹名称不能为空'})
            if len(new_name) > 200:
                return JsonResponse({'code': 1, 'msg': '文件夹名称不能超过200个字符'})
            folder = get_object_or_404(DiskFolder, id=folder_id, owner=request.user, delete_time__isnull=True)
            if folder.name == new_name:
                return JsonResponse({'code': 0, 'msg': '重命名成功', 'data': {'name': new_name}})
            if DiskFolder.objects.filter(owner=request.user, parent=folder.parent, name=new_name, delete_time__isnull=True).exclude(id=folder_id).exists():
                return JsonResponse({'code': 1, 'msg': '同级目录下已存在同名文件夹'})
            old_name = folder.name
            folder.name = new_name
            folder.save()
            self.log_operation(request, 'rename', folder=folder, description=f'重命名文件夹: {old_name} -> {new_name}')
            return JsonResponse({'code': 0, 'msg': '重命名成功', 'data': {'id': folder.id, 'name': folder.name}})
        except Exception as e:
            logger.error(f'重命名文件夹失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'重命名失败: {str(e)}'})


class FileRenameView(BaseDiskView):
    def post(self, request, file_id):
        try:
            new_name = request.POST.get('name', '').strip()
            if not new_name:
                return JsonResponse({'code': 1, 'msg': '文件名称不能为空'})
            if len(new_name) > 200:
                return JsonResponse({'code': 1, 'msg': '文件名称不能超过200个字符'})
            disk_file = get_object_or_404(DiskFile, id=file_id, owner=request.user, delete_time__isnull=True)
            original_ext = os.path.splitext(disk_file.name)[1]
            new_ext = os.path.splitext(new_name)[1]
            if not new_ext and original_ext:
                new_name = f"{new_name}{original_ext}"
            if disk_file.name == new_name:
                return JsonResponse({'code': 0, 'msg': '重命名成功', 'data': {'name': new_name}})
            old_name = disk_file.name
            disk_file.name = new_name
            disk_file.save()
            self.log_operation(request, 'rename', file=disk_file, description=f'重命名文件: {old_name} -> {new_name}')
            return JsonResponse({'code': 0, 'msg': '重命名成功', 'data': {'id': disk_file.id, 'name': disk_file.name}})
        except Exception as e:
            logger.error(f'重命名文件失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'重命名失败: {str(e)}'})


class FileMoveView(BaseDiskView):
    def post(self, request):
        try:
            file_id = request.POST.get('file_id')
            target_folder_id = request.POST.get('target_folder_id', '') or None
            if not file_id:
                return JsonResponse({'code': 1, 'msg': '文件ID不能为空'})
            disk_file = get_object_or_404(DiskFile, id=file_id, owner=request.user, delete_time__isnull=True)
            if target_folder_id:
                target_folder = get_object_or_404(DiskFolder, id=target_folder_id, owner=request.user, delete_time__isnull=True)
                if target_folder == disk_file.folder:
                    return JsonResponse({'code': 0, 'msg': '文件已在目标文件夹中'})
            else:
                target_folder = None
            disk_file.folder = target_folder
            disk_file.save()
            self.log_operation(request, 'move', file=disk_file, description=f'移动文件: {disk_file.name}')
            return JsonResponse({'code': 0, 'msg': '文件移动成功', 'data': {'id': disk_file.id, 'name': disk_file.name}})
        except Exception as e:
            logger.error(f'移动文件失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'移动失败: {str(e)}'})


class FolderMoveView(BaseDiskView):
    def post(self, request, folder_id):
        try:
            target_folder_id = request.POST.get('target_folder_id', '') or None
            folder = get_object_or_404(DiskFolder, id=folder_id, owner=request.user, delete_time__isnull=True)
            if target_folder_id:
                target_folder = get_object_or_404(DiskFolder, id=target_folder_id, owner=request.user, delete_time__isnull=True)
                if target_folder == folder.parent:
                    return JsonResponse({'code': 0, 'msg': '文件夹已在目标位置'})
                if self.is_descendant_folder(target_folder, folder):
                    return JsonResponse({'code': 1, 'msg': '不能将文件夹移动到其子文件夹中'})
            else:
                target_folder = None
            folder.parent = target_folder
            folder.save()
            self.log_operation(request, 'move', folder=folder, description=f'移动文件夹: {folder.name}')
            return JsonResponse({'code': 0, 'msg': '文件夹移动成功', 'data': {'id': folder.id, 'name': folder.name}})
        except Exception as e:
            logger.error(f'移动文件夹失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'移动失败: {str(e)}'})

    def is_descendant_folder(self, potential_parent, potential_child):
        current = potential_parent
        while current:
            if current.id == potential_child.id:
                return True
            current = current.parent
        return False


class FileDeleteView(BaseDiskView):
    def post(self, request, file_id):
        try:
            is_permanent = request.POST.get('permanent') == 'true'
            if is_permanent:
                disk_file = get_object_or_404(DiskFile, id=file_id, owner=request.user)
                file_path = os.path.join(settings.MEDIA_ROOT, disk_file.file_path)
                if os.path.exists(file_path):
                    os.remove(file_path)
                disk_file.delete()
                msg = '文件已永久删除'
            else:
                disk_file = get_object_or_404(DiskFile, id=file_id, owner=request.user, delete_time__isnull=True)
                disk_file.delete_time = timezone.now()
                disk_file.save(update_fields=['delete_time', 'update_time'])
                msg = '文件已移至回收站'
            self.log_operation(request, 'delete', file=disk_file, description=f'{msg}: {disk_file.name}')
            return JsonResponse({'code': 0, 'msg': msg})
        except Exception as e:
            logger.error(f'删除文件失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


class FileRestoreView(BaseDiskView):
    def post(self, request, file_id):
        try:
            disk_file = get_object_or_404(DiskFile, id=file_id, owner=request.user, delete_time__isnull=False)
            disk_file.delete_time = None
            disk_file.save(update_fields=['delete_time', 'update_time'])
            self.log_operation(request, 'restore', file=disk_file, description=f'恢复文件: {disk_file.name}')
            return JsonResponse({'code': 0, 'msg': '文件已恢复'})
        except Exception as e:
            logger.error(f'恢复文件失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'恢复失败: {str(e)}'})


class FolderDeleteView(BaseDiskView):
    def post(self, request, folder_id):
        try:
            is_permanent = request.POST.get('permanent') == 'true'
            if is_permanent:
                folder = get_object_or_404(DiskFolder, id=folder_id, owner=request.user)
                _permanent_delete_folder_recursive(folder)
                msg = '文件夹已永久删除'
            else:
                folder = get_object_or_404(DiskFolder, id=folder_id, owner=request.user, delete_time__isnull=True)
                _soft_delete_folder_recursive(folder)
                msg = '文件夹已移至回收站'
            self.log_operation(request, 'delete', folder=folder, description=f'{msg}: {folder.name}')
            return JsonResponse({'code': 0, 'msg': msg})
        except Exception as e:
            logger.error(f'删除文件夹失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


class FolderRestoreView(BaseDiskView):
    def post(self, request, folder_id):
        try:
            folder = get_object_or_404(DiskFolder, id=folder_id, owner=request.user, delete_time__isnull=False)
            self.restore_folder_recursive(folder)
            self.log_operation(request, 'restore', folder=folder, description=f'恢复文件夹: {folder.name}')
            return JsonResponse({'code': 0, 'msg': '文件夹已恢复'})
        except Exception as e:
            logger.error(f'恢复文件夹失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'恢复失败: {str(e)}'})

    def restore_folder_recursive(self, folder):
        folder.delete_time = None
        folder.save(update_fields=['delete_time', 'update_time'])
        for file in folder.files.filter(delete_time__isnull=False):
            file.delete_time = None
            file.save(update_fields=['delete_time', 'update_time'])
        for child_folder in folder.children.filter(delete_time__isnull=False):
            self.restore_folder_recursive(child_folder)


class RecycleBinClearView(BaseDiskView):
    def post(self, request):
        try:
            deleted_files = DiskFile.objects.filter(owner=request.user, delete_time__isnull=False)
            deleted_folders = DiskFolder.objects.filter(owner=request.user, delete_time__isnull=False)
            file_count = deleted_files.count()
            folder_count = deleted_folders.count()
            for disk_file in deleted_files:
                file_path = os.path.join(settings.MEDIA_ROOT, disk_file.file_path)
                if os.path.exists(file_path):
                    os.remove(file_path)
            deleted_files.delete()
            for folder in deleted_folders:
                _permanent_delete_folder_recursive(folder)
            self.log_operation(request, 'delete', description=f'清空回收站，共删除 {file_count} 个文件，{folder_count} 个文件夹')
            return JsonResponse({'code': 0, 'msg': f'回收站已清空，共删除 {file_count} 个文件，{folder_count} 个文件夹'})
        except Exception as e:
            logger.error(f'清空回收站失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'清空失败: {str(e)}'})
