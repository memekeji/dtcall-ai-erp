from django.urls import path, include
from django.contrib.auth.decorators import permission_required
from apps.system import views
from apps.system import deployment_license_views

app_name = 'system'

urlpatterns = [
    path('deployment/', deployment_license_views.status_view, name='deployment_status'),
    path('deployment/settings/', deployment_license_views.settings_view, name='deployment_settings'),
    path('deployment/renewal/plans/', deployment_license_views.renewal_plans_view, name='deployment_renewal_plans'),
    path('deployment/renewal/orders/', deployment_license_views.create_renewal_order_view, name='deployment_create_order'),
    path('config/', views.config_list, name='config_list'),
    path('config/toggle/', views.config_toggle, name='config_toggle'),
    path('config/update/', views.config_update, name='config_update'),
    path('config/upload-logo/', views.config_upload_logo, name='config_upload_logo'),
    path('config/storage/toggle/', views.storage_config_toggle, name='storage_config_toggle'),
    path('config/storage/set_default/', views.storage_config_set_default, name='storage_config_set_default'),
    path('config/storage/delete/', views.storage_config_delete, name='storage_config_delete'),
    path('config/add/', views.config_form, name='config_add'),
    path('config/<int:pk>/edit/', views.config_form, name='config_edit'),
    
    # 功能模块
    path('module/', views.module_list, name='module_list'),
    path('module/add/', views.module_form, name='module_add'),
    path('module/<int:pk>/edit/', views.module_form, name='module_edit'),
    path('module/<int:pk>/toggle/', views.module_toggle, name='module_toggle'),
    
    
    
    # 操作日志
    path('log/', views.log_list, name='log_list'),
    
    # 附件管理
    path('attachment/', views.attachment_list, name='attachment_list'),
    path('attachment/<int:pk>/delete/', views.attachment_delete, name='attachment_delete'),
    # 禁用尾随斜杠重定向，允许精确匹配文件路径
    path('attachment/<path:file_path>', views.attachment_download, name='attachment_download'),
    
    # 数据备份
    path('backup/', views.backup_list, name='backup_list'),
    path('backup/add/', permission_required('user.add_backup', raise_exception=True)(views.backup_form), name='backup_add'),
    path('backup/<int:pk>/edit/', permission_required('user.change_backup', raise_exception=True)(views.backup_form), name='backup_edit'),
    path('backup/<int:pk>/delete/', permission_required('user.delete_backup', raise_exception=True)(views.delete_backup), name='backup_delete'),
    path('backup/<int:pk>/download/', permission_required('user.download_backup', raise_exception=True)(views.download_backup), name='download_backup'),
    path('backup/<int:pk>/verify/', permission_required('user.change_backup', raise_exception=True)(views.verify_backup), name='verify_backup'),
    path('backup/<int:pk>/drill/', views.drill_backup, name='drill_backup'),
    path('backup/batch-delete/', permission_required('user.batch_delete_backup', raise_exception=True)(views.batch_delete_backups), name='backup_batch_delete'),
    
    # 自动备份策略
    path('backup/policy/', views.backup_policy_list, name='backup_policy_list'),
    path('backup/policy/add/', permission_required('user.change_backup', raise_exception=True)(views.backup_policy_form), name='backup_policy_add'),
    path('backup/policy/<int:pk>/edit/', permission_required('user.change_backup', raise_exception=True)(views.backup_policy_form), name='backup_policy_edit'),
    path('backup/policy/<int:pk>/delete/', permission_required('user.change_backup', raise_exception=True)(views.delete_backup_policy), name='backup_policy_delete'),
    path('backup/policy/<int:pk>/toggle/', permission_required('user.change_backup', raise_exception=True)(views.backup_policy_toggle), name='backup_policy_toggle'),
    
    # 数据还原
    path('restore/', permission_required('user.restore_backup', raise_exception=True)(views.restore_list), name='restore_list'),
    path('restore/<int:pk>/', views.restore_backup, name='restore_backup'),
    
    # 定时任务
    path('task/', views.task_list, name='task_list'),
    path('task/add/', views.task_form, name='task_add'),
    path('task/<int:pk>/edit/', views.task_form, name='task_edit'),
    path('task/<int:pk>/toggle/', views.task_toggle, name='task_toggle'),
    # 菜单管理
    path('menu/', include('apps.system.urls.menu_urls')),
    # 行政办公
    path('admin_office/', include('apps.system.urls.admin_office_urls')),
    # 人事管理 - 部门页面
    path('department/', views.department_page, name='department_page'),
    
    # 存储配置
    path('storage/', include('apps.system.urls.storage_config_urls')),
    
    # 服务配置
    path('config/service/', include('apps.system.urls.service_config_urls')),

    # 在线更新 & 版本管理
    path('version/info/', views.version_info_api, name='version_info_api'),
    path('version/backup/', views.update_backup_api, name='update_backup_api'),
    path('version/update/', views.update_execute_api, name='update_execute_api'),
    path('version/update/status/', views.baota_update_status_api, name='baota_update_status_api'),
    path('version/import-package/', views.update_import_package_api, name='update_import_package_api'),
    path('version/rollback/', views.update_rollback_api, name='update_rollback_api'),
    path('version/health/', views.update_health_api, name='update_health_api'),
]
