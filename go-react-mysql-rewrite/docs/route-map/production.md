# production Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/production/urls.py:10` | `path('api/ai/optimization/<int:plan_id>/', ai_production_optimization, name='ai_production_optimization'),` | pending | |
| `apps/production/urls.py:13` | `path('baseinfo/', views.baseinfo_index, name='baseinfo_index'),` | pending | |
| `apps/production/urls.py:14` | `path('procedure/', views.procedure_list, name='procedure_list'),` | pending | |
| `apps/production/urls.py:15` | `path('procedure/add/', views.procedure_add, name='procedure_add'),` | pending | |
| `apps/production/urls.py:16` | `path(` | pending | |
| `apps/production/urls.py:20` | `path(` | pending | |
| `apps/production/urls.py:25` | `path('procedureset/', views.procedureset_list, name='procedureset_list'),` | pending | |
| `apps/production/urls.py:26` | `path('procedureset/add/', views.procedureset_add, name='procedureset_add'),` | pending | |
| `apps/production/urls.py:27` | `path(` | pending | |
| `apps/production/urls.py:31` | `path(` | pending | |
| `apps/production/urls.py:35` | `path(` | pending | |
| `apps/production/urls.py:40` | `path('bom/', views.bom_list, name='bom_list'),` | pending | |
| `apps/production/urls.py:41` | `path('bom/add/', views.bom_add, name='bom_add'),` | pending | |
| `apps/production/urls.py:42` | `path('bom/edit/<int:pk>/', views.bom_edit, name='bom_edit'),` | pending | |
| `apps/production/urls.py:43` | `path('bom/delete/<int:pk>/', views.bom_delete, name='bom_delete'),` | pending | |
| `apps/production/urls.py:44` | `path('bom/detail/<int:pk>/', views.bom_detail, name='bom_detail'),` | pending | |
| `apps/production/urls.py:45` | `path('bom/copy/<int:pk>/', views.bom_copy, name='bom_copy'),` | pending | |
| `apps/production/urls.py:47` | `path('equipment/', views.equipment_list, name='equipment_list'),` | pending | |
| `apps/production/urls.py:48` | `path('equipment/add/', views.equipment_add, name='equipment_add'),` | pending | |
| `apps/production/urls.py:49` | `path(` | pending | |
| `apps/production/urls.py:53` | `path(` | pending | |
| `apps/production/urls.py:57` | `path(` | pending | |
| `apps/production/urls.py:61` | `path(` | pending | |
| `apps/production/urls.py:67` | `path('data/', views.data_collection_list, name='data_collection_list'),` | pending | |
| `apps/production/urls.py:68` | `path('data/add/', views.data_collection_add, name='data_collection_add'),` | pending | |
| `apps/production/urls.py:69` | `path(` | pending | |
| `apps/production/urls.py:75` | `path('data/source/', views.data_source_list, name='data_source_list'),` | pending | |
| `apps/production/urls.py:76` | `path('data/source/add/', views.data_source_add, name='data_source_add'),` | pending | |
| `apps/production/urls.py:77` | `path(` | pending | |
| `apps/production/urls.py:81` | `path(` | pending | |
| `apps/production/urls.py:85` | `path(` | pending | |
| `apps/production/urls.py:89` | `path(` | pending | |
| `apps/production/urls.py:93` | `path(` | pending | |
| `apps/production/urls.py:99` | `path('data/mapping/', views.data_mapping_list, name='data_mapping_list'),` | pending | |
| `apps/production/urls.py:100` | `path('data/mapping/add/', views.data_mapping_add, name='data_mapping_add'),` | pending | |
| `apps/production/urls.py:101` | `path(` | pending | |
| `apps/production/urls.py:105` | `path(` | pending | |
| `apps/production/urls.py:109` | `path(` | pending | |
| `apps/production/urls.py:115` | `path(` | pending | |
| `apps/production/urls.py:119` | `path(` | pending | |
| `apps/production/urls.py:125` | `path('data/point/', views.data_point_list, name='data_point_list'),` | pending | |
| `apps/production/urls.py:128` | `path(` | pending | |
| `apps/production/urls.py:132` | `path(` | pending | |
| `apps/production/urls.py:136` | `path('data/task/<int:pk>/edit/',` | pending | |
| `apps/production/urls.py:139` | `path('data/task/<int:pk>/delete/',` | pending | |
| `apps/production/urls.py:142` | `path('data/task/<int:pk>/trigger/',` | pending | |
| `apps/production/urls.py:147` | `path('sop/', views.sop_list, name='sop_list'),` | pending | |
| `apps/production/urls.py:148` | `path('sop/add/', views.sop_add, name='sop_add'),` | pending | |
| `apps/production/urls.py:149` | `path('sop/edit/<int:pk>/', views.sop_edit, name='sop_edit'),` | pending | |
| `apps/production/urls.py:150` | `path('sop/detail/<int:pk>/', views.sop_detail, name='sop_detail'),` | pending | |
| `apps/production/urls.py:151` | `path('sop/copy/<int:pk>/', views.sop_copy, name='sop_copy'),` | pending | |
| `apps/production/urls.py:152` | `path('sop/delete/<int:pk>/', views.sop_delete, name='sop_delete'),` | pending | |
| `apps/production/urls.py:155` | `path('task/', views.production_task_index, name='production_task_index'),` | pending | |
| `apps/production/urls.py:156` | `path(` | pending | |
| `apps/production/urls.py:160` | `path(` | pending | |
| `apps/production/urls.py:164` | `path(` | pending | |
| `apps/production/urls.py:168` | `path(` | pending | |
| `apps/production/urls.py:172` | `path(` | pending | |
| `apps/production/urls.py:178` | `path(` | pending | |
| `apps/production/urls.py:182` | `path(` | pending | |
| `apps/production/urls.py:186` | `path(` | pending | |
| `apps/production/urls.py:190` | `path(` | pending | |
| `apps/production/urls.py:194` | `path(` | pending | |
| `apps/production/urls.py:198` | `path(` | pending | |
| `apps/production/urls.py:202` | `path(` | pending | |
| `apps/production/urls.py:206` | `path(` | pending | |
| `apps/production/urls.py:210` | `path(` | pending | |
| `apps/production/urls.py:214` | `path(` | pending | |
| `apps/production/urls.py:220` | `path('quality/', views.quality_check_list, name='quality_check_list'),` | pending | |
| `apps/production/urls.py:221` | `path('quality/add/', views.quality_check_add, name='quality_check_add'),` | pending | |
| `apps/production/urls.py:222` | `path(` | pending | |
| `apps/production/urls.py:226` | `path(` | pending | |
| `apps/production/urls.py:230` | `path(` | pending | |
| `apps/production/urls.py:236` | `path('process/', views.process_route_list, name='process_route_list'),` | pending | |
| `apps/production/urls.py:237` | `path('process/add/', views.process_route_add, name='process_route_add'),` | pending | |
| `apps/production/urls.py:238` | `path(` | pending | |
| `apps/production/urls.py:242` | `path(` | pending | |
| `apps/production/urls.py:246` | `path(` | pending | |
| `apps/production/urls.py:250` | `path(` | pending | |
| `apps/production/urls.py:256` | `path('technology/', views.resource_scheduling, name='resource_scheduling'),` | pending | |
| `apps/production/urls.py:257` | `path(` | pending | |
| `apps/production/urls.py:261` | `path('scheduling/bottleneck/',` | pending | |
| `apps/production/urls.py:264` | `path(` | pending | |
| `apps/production/urls.py:268` | `path('scheduling/gantt/', views.gantt_chart_data, name='gantt_chart_data'),` | pending | |
| `apps/production/urls.py:269` | `path(` | pending | |
| `apps/production/urls.py:273` | `path(` | pending | |
| `apps/production/urls.py:279` | `path(` | pending | |
| `apps/production/urls.py:283` | `path(` | pending | |
| `apps/production/urls.py:287` | `path(` | pending | |
| `apps/production/urls.py:291` | `path(` | pending | |
| `apps/production/urls.py:295` | `path(` | pending | |
| `apps/production/urls.py:299` | `path(` | pending | |
| `apps/production/urls.py:305` | `path('alert/', views.alert_list, name='alert_list'),` | pending | |
| `apps/production/urls.py:306` | `path('alert/api/', views.alert_api, name='alert_api'),` | pending | |
| `apps/production/urls.py:307` | `path(` | pending | |
| `apps/production/urls.py:313` | `path('analysis/', views.performance_analysis, name='performance_analysis'),` | pending | |
| `apps/production/urls.py:314` | `path(` | pending | |
| `apps/production/urls.py:318` | `path(` | pending | |
| `apps/production/urls.py:322` | `path(` | pending | |
| `apps/production/urls.py:326` | `path(` | pending | |
| `apps/production/urls.py:330` | `path(` | pending | |
| `apps/production/urls.py:334` | `path('statistics/cost/', views.statistics_cost, name='statistics_cost'),` | pending | |
| `apps/production/urls.py:335` | `path(` | pending | |
| `apps/production/urls.py:339` | `path(` | pending | |
| `apps/production/urls.py:345` | `path(` | pending | |
| `apps/production/urls.py:349` | `path(` | pending | |
| `apps/production/urls.py:353` | `path('order/change/<int:pk>/edit/',` | pending | |
| `apps/production/urls.py:356` | `path('order/change/<int:pk>/approve/',` | pending | |
| `apps/production/urls.py:359` | `path('order/change/<int:pk>/execute/',` | pending | |
| `apps/production/urls.py:364` | `path(` | pending | |
| `apps/production/urls.py:368` | `path(` | pending | |
| `apps/production/urls.py:372` | `path('line/dayplan/<int:pk>/edit/',` | pending | |
| `apps/production/urls.py:375` | `path('line/dayplan/<int:pk>/delete/',` | pending | |
| `apps/production/urls.py:380` | `path('material/', views.material_management_dashboard, name='material_management_dashboard'),` | pending | |
| `apps/production/urls.py:381` | `path(` | pending | |
| `apps/production/urls.py:385` | `path(` | pending | |
| `apps/production/urls.py:389` | `path(` | pending | |
| `apps/production/urls.py:393` | `path(` | pending | |
| `apps/production/urls.py:397` | `path(` | pending | |
| `apps/production/urls.py:401` | `path(` | pending | |
| `apps/production/urls.py:405` | `path(` | pending | |
| `apps/production/urls.py:409` | `path(` | pending | |
| `apps/production/urls.py:413` | `path(` | pending | |
| `apps/production/urls.py:417` | `path(` | pending | |
| `apps/production/urls.py:421` | `path(` | pending | |
| `apps/production/urls.py:425` | `path(` | pending | |
| `apps/production/urls.py:429` | `path(` | pending | |
| `apps/production/urls.py:433` | `path(` | pending | |
| `apps/production/urls.py:437` | `path(` | pending | |
| `apps/production/urls.py:441` | `path(` | pending | |
| `apps/production/urls.py:445` | `path(` | pending | |
| `apps/production/urls.py:449` | `path(` | pending | |
| `apps/production/urls.py:453` | `path(` | pending | |
| `apps/production/urls.py:457` | `path(` | pending | |
| `apps/production/urls.py:461` | `path(` | pending | |
| `apps/production/urls.py:465` | `path(` | pending | |
| `apps/production/urls.py:469` | `path(` | pending | |
| `apps/production/urls.py:473` | `path(` | pending | |
| `apps/production/urls.py:477` | `path(` | pending | |
| `apps/production/urls.py:481` | `path(` | pending | |
| `apps/production/urls.py:485` | `path(` | pending | |
| `apps/production/urls.py:491` | `path(` | pending | |
| `apps/production/urls.py:495` | `path('completion/report/add/',` | pending | |
| `apps/production/urls.py:498` | `path('completion/report/<int:pk>/edit/',` | pending | |
| `apps/production/urls.py:501` | `path('completion/report/<int:pk>/approve/',` | pending | |
| `apps/production/urls.py:504` | `path('completion/report/<int:pk>/red-flush/',` | pending | |
| `apps/production/urls.py:507` | `path(` | pending | |
| `apps/production/urls.py:511` | `path('completion/red-flush/add/',` | pending | |
| `apps/production/urls.py:514` | `path('completion/red-flush/<int:pk>/approve/',` | pending | |
| `apps/production/urls.py:517` | `path('completion/red-flush/<int:pk>/execute/',` | pending | |
| `apps/production/urls.py:520` | `path(` | pending | |
| `apps/production/urls.py:524` | `path(` | pending | |
| `apps/production/urls.py:528` | `path(` | pending | |
| `apps/production/urls.py:532` | `path(` | pending | |
| `apps/production/urls.py:536` | `path(` | pending | |
| `apps/production/urls.py:540` | `path(` | pending | |
| `apps/production/urls.py:544` | `path(` | pending | |
| `apps/production/urls.py:550` | `path(` | pending | |
| `apps/production/urls.py:554` | `path('order/confirmation/add/',` | pending | |
| `apps/production/urls.py:557` | `path(` | pending | |
| `apps/production/urls.py:561` | `path('resource/consumption/add/',` | pending | |
| `apps/production/urls.py:566` | `path('', views.baseinfo_index, name='production_index'),` | pending | |
