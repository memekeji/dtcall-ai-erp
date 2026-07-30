# project Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/project/api_urls.py:35` | `path('', include(router.urls)),` | pending | |
| `apps/project/urls.py:9` | `path('api/', include('apps.project.api_urls')),` | pending | |
| `apps/project/urls.py:11` | `path('', views.ProjectListView.as_view(), name='project_list'),` | pending | |
| `apps/project/urls.py:12` | `path('list/', views.ProjectListView.as_view(), name='project_list_page'),` | pending | |
| `apps/project/urls.py:13` | `path('datalist/', views.ProjectListView.as_view(), name='project_datalist'),` | pending | |
| `apps/project/urls.py:14` | `path(` | pending | |
| `apps/project/urls.py:18` | `path('add/', views.ProjectAddView.as_view(), name='project_add'),` | pending | |
| `apps/project/urls.py:19` | `path(` | pending | |
| `apps/project/urls.py:23` | `path(` | pending | |
| `apps/project/urls.py:29` | `path(` | pending | |
| `apps/project/urls.py:33` | `path(` | pending | |
| `apps/project/urls.py:37` | `path(` | pending | |
| `apps/project/urls.py:41` | `path(` | pending | |
| `apps/project/urls.py:45` | `path('category/delete/<int:category_id>/',` | pending | |
| `apps/project/urls.py:50` | `path('stage/', views.project_stage_list, name='project_stage_list'),` | pending | |
| `apps/project/urls.py:51` | `path('stage/add/', views.project_stage_form, name='project_stage_add'),` | pending | |
| `apps/project/urls.py:52` | `path(` | pending | |
| `apps/project/urls.py:58` | `path('worktype/', views.work_type_list, name='work_type_list'),` | pending | |
| `apps/project/urls.py:59` | `path('worktype/add/', views.work_type_form, name='work_type_add'),` | pending | |
| `apps/project/urls.py:60` | `path(` | pending | |
| `apps/project/urls.py:66` | `path(` | pending | |
| `apps/project/urls.py:70` | `path(` | pending | |
| `apps/project/urls.py:74` | `path(` | pending | |
| `apps/project/urls.py:78` | `path(` | pending | |
| `apps/project/urls.py:82` | `path('document/delete/<int:doc_id>/',` | pending | |
| `apps/project/urls.py:85` | `path('document/detail/<int:doc_id>/',` | pending | |
| `apps/project/urls.py:88` | `path('document/onlyoffice/<int:doc_id>/',` | pending | |
| `apps/project/urls.py:91` | `path('document/onlyoffice/config/<int:doc_id>/',` | pending | |
| `apps/project/urls.py:94` | `path('document/onlyoffice/file/',` | pending | |
| `apps/project/urls.py:97` | `path('document/onlyoffice/callback/<int:doc_id>/',` | pending | |
| `apps/project/urls.py:100` | `path('document/onlyoffice/temp/',` | pending | |
| `apps/project/urls.py:103` | `path('document/onlyoffice/temp/config/',` | pending | |
| `apps/project/urls.py:106` | `path(` | pending | |
| `apps/project/urls.py:112` | `path(` | pending | |
| `apps/project/urls.py:116` | `path('adm/project/document/datalist/',` | pending | |
| `apps/project/urls.py:119` | `path('adm/project/document/add/',` | pending | |
| `apps/project/urls.py:122` | `path('adm/project/document/edit/<int:doc_id>/',` | pending | |
| `apps/project/urls.py:125` | `path('adm/project/document/delete/<int:doc_id>/',` | pending | |
| `apps/project/urls.py:128` | `path('adm/project/document/detail/<int:doc_id>/',` | pending | |
| `apps/project/urls.py:131` | `path('adm/project/document/upload/',` | pending | |
| `apps/project/urls.py:136` | `path('ai/progress-analysis/',` | pending | |
| `apps/project/urls.py:139` | `path('ai/progress-analysis/<int:project_id>/',` | pending | |
| `apps/project/urls.py:142` | `path('ai/risk-prediction/',` | pending | |
| `apps/project/urls.py:145` | `path('ai/risk-prediction/<int:project_id>/',` | pending | |
| `apps/project/urls.py:148` | `path('ai/risk-prediction/detail/<int:analysis_id>/',` | pending | |
| `apps/project/urls.py:153` | `path(` | pending | |
| `apps/project/urls.py:157` | `path(` | pending | |
