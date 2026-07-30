# disk Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/disk/urls.py:9` | `path('', views.DiskIndexView.as_view(), name='index'),` | pending | |
| `apps/disk/urls.py:10` | `path('personal/', views.PersonalDiskView.as_view(), name='personal'),` | pending | |
| `apps/disk/urls.py:11` | `path('share/', views.SharedDiskView.as_view(), name='shared'),` | pending | |
| `apps/disk/urls.py:12` | `path('share/children/', views.SharedFolderChildrenView.as_view(), name='shared_children'),` | pending | |
| `apps/disk/urls.py:13` | `path('recycle/', views.RecycleBinView.as_view(), name='recycle'),` | pending | |
| `apps/disk/urls.py:14` | `path('starred/', views.StarredFilesView.as_view(), name='starred'),` | pending | |
| `apps/disk/urls.py:17` | `path('upload/', views.FileUploadView.as_view(), name='file_upload'),` | pending | |
| `apps/disk/urls.py:18` | `path(` | pending | |
| `apps/disk/urls.py:22` | `path(` | pending | |
| `apps/disk/urls.py:26` | `path(` | pending | |
| `apps/disk/urls.py:30` | `path(` | pending | |
| `apps/disk/urls.py:36` | `path(` | pending | |
| `apps/disk/urls.py:40` | `path(` | pending | |
| `apps/disk/urls.py:44` | `path(` | pending | |
| `apps/disk/urls.py:48` | `path(` | pending | |
| `apps/disk/urls.py:52` | `path(` | pending | |
| `apps/disk/urls.py:58` | `path(` | pending | |
| `apps/disk/urls.py:64` | `path('search/', views.FileSearchView.as_view(), name='file_search'),` | pending | |
| `apps/disk/urls.py:67` | `path(` | pending | |
| `apps/disk/urls.py:71` | `path(` | pending | |
| `apps/disk/urls.py:75` | `path(` | pending | |
| `apps/disk/urls.py:79` | `path(` | pending | |
| `apps/disk/urls.py:83` | `path(` | pending | |
| `apps/disk/urls.py:87` | `path(` | pending | |
| `apps/disk/urls.py:93` | `path(` | pending | |
| `apps/disk/urls.py:99` | `path(` | pending | |
| `apps/disk/urls.py:103` | `path(` | pending | |
| `apps/disk/urls.py:107` | `path(` | pending | |
| `apps/disk/urls.py:111` | `path(` | pending | |
| `apps/disk/urls.py:115` | `path(` | pending | |
| `apps/disk/urls.py:119` | `path(` | pending | |
| `apps/disk/urls.py:123` | `path('permission/user/list/existing/',` | pending | |
| `apps/disk/urls.py:126` | `path(` | pending | |
| `apps/disk/urls.py:130` | `path(` | pending | |
| `apps/disk/urls.py:134` | `path(` | pending | |
| `apps/disk/urls.py:138` | `path('permission/dept/list/existing/',` | pending | |
| `apps/disk/urls.py:141` | `path(` | pending | |
| `apps/disk/urls.py:147` | `path('preview/', views.PreviewView.as_view(), name='preview'),` | pending | |
| `apps/disk/urls.py:148` | `path(` | pending | |
| `apps/disk/urls.py:152` | `path(` | pending | |
| `apps/disk/urls.py:156` | `path(` | pending | |
| `apps/disk/urls.py:160` | `path(` | pending | |
| `apps/disk/urls.py:164` | `path(` | pending | |
| `apps/disk/urls.py:168` | `path(` | pending | |
| `apps/disk/urls.py:172` | `path(` | pending | |
| `apps/disk/urls.py:178` | `path('disk_list/', views.disk_list, name='disk_list'),` | pending | |
| `apps/disk/urls.py:179` | `path('disk_add/', views.disk_add, name='disk_add'),` | pending | |
| `apps/disk/urls.py:180` | `path('disk_edit/<int:id>/', views.disk_edit, name='disk_edit'),` | pending | |
| `apps/disk/urls.py:181` | `path('disk_delete/<int:id>/', views.disk_delete, name='disk_delete'),` | pending | |
| `apps/disk/urls.py:184` | `path('ai/analyze/<int:file_id>/', ai_views.FileAIAssistantView.as_view(), name='ai_analyze'),` | pending | |
