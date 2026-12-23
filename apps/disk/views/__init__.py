# Re-exports all public names for backward compatibility.
# IMPORTANT: user_can_access_shared_file is imported by apps.ai.services.chat_attachments
# get_preview_cache_key is imported by apps.disk.tests_onlyoffice

from ._shared import (
    handle_preview_errors,
    validate_file_path_security,
    build_share_download_url,
    get_client_ip,
    get_user_department_id,
    normalize_permission_level,
    get_item_permission_level,
    get_user_shared_permission_level,
    add_no_cache_headers,
    ensure_modern_disk_ui,
    get_permission_target_params,
    get_permission_target_item,
    build_department_tree,
    get_shared_source_labels,
    get_shared_source_detail,
    annotate_shared_items,
    user_can_access_shared_folder,
    user_can_access_shared_file,
    user_can_edit_shared_file,
    filter_accessible_shared_folders,
    filter_accessible_shared_files,
    validate_share_preview_access,
    resolve_onlyoffice_access,
    get_preview_cache_key,
    get_preview_from_cache,
    set_preview_to_cache,
    invalidate_preview_cache,
    _soft_delete_folder_recursive,
    _permanent_delete_folder_recursive,
    BaseDiskView,
)

from .navigation import (
    DiskIndexView,
    StarredFilesView,
    disk_metadata_response,
    PersonalDiskView,
    SharedDiskView,
    SharedFolderChildrenView,
    RecycleBinView,
    FileSearchView,
    disk_list,
    disk_add,
    disk_edit,
    disk_delete,
)

from .sharing import (
    FileShareCreateView,
    FileShareManageView,
    FileShareView,
    SharePreviewView,
    ShareDownloadView,
    ShareActionView,
    ShareFolderView,
)

from .preview_office import (
    PreviewView,
    OnlyOfficeEditorView,
    OnlyOfficeConfigView,
    OnlyOfficeDocumentView,
    OnlyOfficeCallbackView,
    FilePreviewView,
    ImageThumbnailView,
)

from .file_ops import (
    FileStarToggleView,
    FileUploadView,
    FileDownloadView,
    FolderCreateView,
    FolderRenameView,
    FileRenameView,
    FileMoveView,
    FolderMoveView,
    FileDeleteView,
    FileRestoreView,
    FolderDeleteView,
    FolderRestoreView,
    RecycleBinClearView,
)

from .permissions import (
    PermissionManageView,
    PermissionManageLegacyView,
    UserPermissionView,
    UserPermissionAddView,
    UserPermissionRemoveView,
    UserPermissionListView,
    ExistingPermissionUsersView,
    DeptPermissionView,
    DeptPermissionAddView,
    DeptPermissionRemoveView,
    ExistingPermissionDepartmentsView,
    PermissionSaveView,
)
