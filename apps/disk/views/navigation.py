from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse
from django.db.models import Q, Sum
from django.contrib.auth.decorators import login_required
from ..models import DiskFile, DiskFolder
from ._shared import (
    BaseDiskView,
    user_can_access_shared_folder, user_can_access_shared_file,
    filter_accessible_shared_folders, filter_accessible_shared_files,
    annotate_shared_items,
)

import logging

logger = logging.getLogger('apps.disk.views')


def disk_metadata_response(request, folders, files):
    from apps.common.views_utils import get_pagination_params

    page, limit = get_pagination_params(request)
    start = (page - 1) * limit

    def metadata(items):
        count = len(items) if isinstance(items, list) else items.count()
        return [{
            'id': item.pk, 'name': item.name, 'owner_id': item.owner_id,
            'parent_id': item.parent_id if isinstance(item, DiskFolder) else item.folder_id,
            'file_type': getattr(item, 'file_type', None), 'file_size': getattr(item, 'file_size', None),
            'update_time': item.update_time, 'delete_time': item.delete_time,
        } for item in items[start:start + limit]], count

    folder_rows, folder_count = metadata(folders)
    file_rows, file_count = metadata(files)
    return JsonResponse({'code': 0, 'msg': 'success', 'data': {'folders': folder_rows, 'files': file_rows},
                         'folder_count': folder_count, 'file_count': file_count,
                         'has_next': start + limit < max(folder_count, file_count)})


class DiskIndexView(BaseDiskView):
    def get(self, request):
        user_files = DiskFile.objects.filter(owner=request.user, delete_time__isnull=True)
        user_folders = DiskFolder.objects.filter(owner=request.user, delete_time__isnull=True)
        total_size = user_files.aggregate(total=Sum('file_size'))['total'] or 0
        file_count = user_files.count()
        folder_count = user_folders.count()
        recent_files = user_files.order_by('-update_time')[:10]
        starred_files = user_files.filter(is_starred=True)[:10]
        context = {
            'total_size': total_size,
            'file_count': file_count,
            'folder_count': folder_count,
            'recent_files': recent_files,
            'starred_files': starred_files,
        }
        return render(request, 'disk/index.html', context)


class StarredFilesView(BaseDiskView):
    def get(self, request):
        starred_files = DiskFile.objects.filter(
            owner=request.user, delete_time__isnull=True, is_starred=True
        ).order_by('-update_time')
        context = {'starred_files': starred_files}
        return render(request, 'disk/starred_files.html', context)


class PersonalDiskView(BaseDiskView):
    def get(self, request):
        folder_id = request.GET.get('folder_id', '')
        search_term = request.GET.get('search', '')
        current_folder = None
        if folder_id:
            current_folder = get_object_or_404(
                DiskFolder, id=folder_id, owner=request.user, delete_time__isnull=True)
        breadcrumbs = []
        if current_folder:
            folder = current_folder
            while folder:
                breadcrumbs.insert(0, folder)
                folder = folder.parent
        folder_conditions = Q(owner=request.user, parent=current_folder, delete_time__isnull=True)
        file_conditions = Q(owner=request.user, folder=current_folder, delete_time__isnull=True)
        if search_term:
            folder_conditions &= Q(name__icontains=search_term)
            file_conditions &= Q(name__icontains=search_term)
        folders = DiskFolder.objects.filter(folder_conditions).order_by('name')
        sort_by = request.GET.get('sort', 'update_time')
        order = request.GET.get('order', 'desc')
        sort_field_mapping = {
            'upload_time': 'update_time',
            'size': 'file_size',
            'views': 'view_count',
            'downloads': 'download_count',
        }
        sort_field = sort_field_mapping.get(sort_by, 'update_time')
        order_by = f'-{sort_field}' if order == 'desc' else sort_field
        files = DiskFile.objects.filter(file_conditions).order_by(order_by)
        context = {
            'current_folder': current_folder,
            'breadcrumbs': breadcrumbs,
            'folders': folders,
            'files': files,
        }
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'page' in request.GET:
            return disk_metadata_response(request, folders, files)
        return render(request, 'disk/personal.html', context)


class SharedDiskView(BaseDiskView):
    def get(self, request):
        folder_id = request.GET.get('folder_id')
        if folder_id:
            current_folder = get_object_or_404(DiskFolder, id=folder_id, delete_time__isnull=True)
            if not user_can_access_shared_folder(request.user, current_folder):
                return HttpResponse('您没有权限访问该共享文件夹', status=403)
            shared_folders = filter_accessible_shared_folders(
                request.user,
                DiskFolder.objects.filter(
                    parent=current_folder, delete_time__isnull=True
                ).select_related('owner', 'parent').prefetch_related('shared_users', 'shared_departments').order_by('name')
            )
            shared_files = filter_accessible_shared_files(
                request.user,
                DiskFile.objects.filter(
                    folder=current_folder, delete_time__isnull=True
                ).select_related('owner', 'folder').prefetch_related('shared_users', 'shared_departments').order_by('-update_time')
            )
            shared_folders = annotate_shared_items(request.user, shared_folders)
            shared_files = annotate_shared_items(request.user, shared_files)
        else:
            current_folder = None
            shared_files = DiskFile.objects.filter(
                delete_time__isnull=True
            ).exclude(owner=request.user).select_related('owner', 'folder').prefetch_related('shared_users', 'shared_departments').order_by('-update_time')
            shared_files = filter_accessible_shared_files(request.user, shared_files)
            shared_folders = DiskFolder.objects.filter(
                delete_time__isnull=True
            ).exclude(owner=request.user).select_related('owner', 'parent').prefetch_related('shared_users', 'shared_departments').order_by('name')
            shared_folders = filter_accessible_shared_folders(request.user, shared_folders)
            shared_files = annotate_shared_items(request.user, shared_files)
            shared_folders = annotate_shared_items(request.user, shared_folders)
        breadcrumbs = []
        cursor = current_folder
        while cursor:
            breadcrumbs.insert(0, cursor)
            cursor = cursor.parent
        context = {
            'current_folder': current_folder,
            'breadcrumbs': breadcrumbs,
            'shared_files': shared_files,
            'shared_folders': shared_folders,
        }
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'page' in request.GET:
            return disk_metadata_response(request, shared_folders, shared_files)
        return render(request, 'disk/shared.html', context)


class SharedFolderChildrenView(BaseDiskView):
    def get(self, request):
        folder_id = request.GET.get('folder_id')
        if not folder_id:
            return JsonResponse({'code': 1, 'msg': '参数错误'})
        folder = get_object_or_404(DiskFolder, id=folder_id, delete_time__isnull=True)
        if not user_can_access_shared_folder(request.user, folder):
            return JsonResponse({'code': 1, 'msg': '没有权限访问该共享文件夹'})
        folders = filter_accessible_shared_folders(
            request.user,
            DiskFolder.objects.filter(
                parent=folder, delete_time__isnull=True
            ).select_related('owner', 'parent').prefetch_related('shared_users', 'shared_departments').order_by('name')
        )
        files = filter_accessible_shared_files(
            request.user,
            DiskFile.objects.filter(
                folder=folder, delete_time__isnull=True
            ).select_related('owner', 'folder').prefetch_related('shared_users', 'shared_departments').order_by('-update_time')
        )
        return JsonResponse({
            'code': 0, 'msg': 'success',
            'data': {
                'folders': [{'id': item.id, 'name': item.name, 'owner': item.owner.username, 'update_time': item.update_time.strftime('%Y-%m-%d %H:%M')} for item in folders],
                'files': [{'id': item.id, 'name': item.name, 'owner': item.owner.username, 'file_type': item.file_type, 'size': item.get_size_display(), 'update_time': item.update_time.strftime('%Y-%m-%d %H:%M')} for item in files],
            }
        })


class RecycleBinView(BaseDiskView):
    def get(self, request):
        deleted_files = DiskFile.objects.filter(owner=request.user, delete_time__isnull=False).order_by('-delete_time')
        deleted_folders = DiskFolder.objects.filter(owner=request.user, delete_time__isnull=False).order_by('-delete_time')
        context = {'deleted_files': deleted_files, 'deleted_folders': deleted_folders}
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'page' in request.GET:
            return disk_metadata_response(request, deleted_folders, deleted_files)
        return render(request, 'disk/recycle.html', context)


class FileSearchView(BaseDiskView):
    def get(self, request):
        query = request.GET.get('q', '').strip()
        file_type = request.GET.get('type', '')
        if not query:
            return JsonResponse({'code': 1, 'msg': '搜索关键词不能为空'})
        search_conditions = Q(owner=request.user, delete_time__isnull=True)
        search_conditions &= (Q(name__icontains=query) | Q(original_name__icontains=query))
        if file_type:
            search_conditions &= Q(file_type=file_type)
        files = DiskFile.objects.filter(search_conditions).order_by('-update_time')[:50]
        folder_conditions = Q(owner=request.user, delete_time__isnull=True)
        folder_conditions &= Q(name__icontains=query)
        folders = DiskFolder.objects.filter(folder_conditions).order_by('-update_time')[:20]
        results = []
        for folder in folders:
            results.append({
                'type': 'folder', 'id': folder.id, 'name': folder.name,
                'path': folder.get_full_path(),
                'create_time': folder.create_time.strftime('%Y-%m-%d %H:%M'),
                'update_time': folder.update_time.strftime('%Y-%m-%d %H:%M'),
            })
        for file in files:
            results.append({
                'type': 'file', 'id': file.id, 'name': file.name,
                'original_name': file.original_name, 'file_type': file.file_type,
                'file_size': file.get_size_display(),
                'folder_path': file.folder.get_full_path() if file.folder else '根目录',
                'create_time': file.create_time.strftime('%Y-%m-%d %H:%M'),
                'update_time': file.update_time.strftime('%Y-%m-%d %H:%M'),
            })
        return JsonResponse({'code': 0, 'msg': 'success', 'data': {'query': query, 'total': len(results), 'results': results}})


@login_required
def disk_list(request):
    return redirect('disk:personal')


@login_required
def disk_add(request):
    return redirect('disk:personal')


@login_required
def disk_edit(request, id):
    return redirect('disk:personal')


@login_required
def disk_delete(request, id):
    return redirect('disk:personal')
