# customer Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/customer/urls.py:16` | `path('crm/leads/', crm_views.crm_lead_list, name='crm_lead_list'),` | pending | |
| `apps/customer/urls.py:17` | `path('crm/leads/data/', crm_views.crm_lead_list_data, name='crm_lead_list_data'),` | pending | |
| `apps/customer/urls.py:18` | `path('crm/leads/create/', crm_views.crm_lead_create, name='crm_lead_create'),` | pending | |
| `apps/customer/urls.py:19` | `path('crm/leads/<int:pk>/', crm_views.crm_lead_detail, name='crm_lead_detail'),` | pending | |
| `apps/customer/urls.py:20` | `path('crm/leads/<int:pk>/edit/', crm_views.crm_lead_edit, name='crm_lead_edit'),` | pending | |
| `apps/customer/urls.py:21` | `path('crm/leads/<int:pk>/convert/', crm_views.crm_lead_convert, name='crm_lead_convert'),` | pending | |
| `apps/customer/urls.py:22` | `path(` | pending | |
| `apps/customer/urls.py:27` | `path('crm/leads/actions/assign/', crm_views.crm_lead_assign, name='crm_lead_assign'),` | pending | |
| `apps/customer/urls.py:28` | `path(` | pending | |
| `apps/customer/urls.py:33` | `path('crm/workbench/', crm_views.crm_workbench, name='crm_workbench'),` | pending | |
| `apps/customer/urls.py:34` | `path('crm/customer-success/', crm_views.crm_customer_success, name='crm_customer_success'),` | pending | |
| `apps/customer/urls.py:35` | `path('crm/campaigns/', crm_views.crm_campaign_list, name='crm_campaign_list'),` | pending | |
| `apps/customer/urls.py:36` | `path('crm/campaigns/create/', crm_views.crm_campaign_create, name='crm_campaign_create'),` | pending | |
| `apps/customer/urls.py:37` | `path('crm/campaigns/<int:pk>/audience/', crm_views.crm_campaign_build_audience, name='crm_campaign_build_audience'),` | pending | |
| `apps/customer/urls.py:38` | `path('crm/campaigns/<int:pk>/queue/', crm_views.crm_campaign_queue_delivery, name='crm_campaign_queue_delivery'),` | pending | |
| `apps/customer/urls.py:39` | `path('crm/customers/<int:pk>/merge/', crm_views.crm_customer_merge, name='crm_customer_merge'),` | pending | |
| `apps/customer/urls.py:40` | `path('crm/customers/export/', crm_views.crm_customer_export, name='crm_customer_export'),` | pending | |
| `apps/customer/urls.py:41` | `path('crm/dashboard/', crm_views.crm_dashboard, name='crm_dashboard'),` | pending | |
| `apps/customer/urls.py:42` | `path('crm/forecast/', crm_views.crm_forecast, name='crm_forecast'),` | pending | |
| `apps/customer/urls.py:43` | `path('crm/opportunities/', crm_views.crm_opportunity_list, name='crm_opportunity_list'),` | pending | |
| `apps/customer/urls.py:44` | `path('crm/opportunities/data/', crm_views.crm_opportunity_list_data, name='crm_opportunity_list_data'),` | pending | |
| `apps/customer/urls.py:45` | `path('crm/opportunities/<int:pk>/', crm_views.crm_opportunity_detail, name='crm_opportunity_detail'),` | pending | |
| `apps/customer/urls.py:46` | `path('crm/opportunities/<int:pk>/stage/', crm_views.crm_opportunity_stage_move, name='crm_opportunity_stage_move'),` | pending | |
| `apps/customer/urls.py:47` | `path('crm/activities-tasks/', crm_views.crm_activity_task_center, name='crm_activity_task_center'),` | pending | |
| `apps/customer/urls.py:48` | `path('crm/activities/', crm_views.crm_activity_create, name='crm_activity_create'),` | pending | |
| `apps/customer/urls.py:49` | `path('crm/tasks/', crm_views.crm_task_create, name='crm_task_create'),` | pending | |
| `apps/customer/urls.py:50` | `path('crm/tasks/<int:pk>/complete/', crm_views.crm_task_complete, name='crm_task_complete'),` | pending | |
| `apps/customer/urls.py:51` | `path('crm/quotes/', crm_views.crm_quote_list, name='crm_quote_list'),` | pending | |
| `apps/customer/urls.py:52` | `path('crm/quotes/create/', crm_views.crm_quote_create, name='crm_quote_create'),` | pending | |
| `apps/customer/urls.py:53` | `path('crm/quotes/<int:pk>/', crm_views.crm_quote_detail, name='crm_quote_detail'),` | pending | |
| `apps/customer/urls.py:54` | `path('crm/quotes/<int:pk>/lines/', crm_views.crm_quote_add_line, name='crm_quote_add_line'),` | pending | |
| `apps/customer/urls.py:55` | `path('crm/quotes/<int:pk>/submit/', crm_views.crm_quote_submit, name='crm_quote_submit'),` | pending | |
| `apps/customer/urls.py:56` | `path('crm/quotes/<int:pk>/approve/', crm_views.crm_quote_approve, name='crm_quote_approve'),` | pending | |
| `apps/customer/urls.py:57` | `path('crm/quotes/<int:pk>/reject/', crm_views.crm_quote_reject, name='crm_quote_reject'),` | pending | |
| `apps/customer/urls.py:58` | `path('crm/quotes/<int:pk>/revise/', crm_views.crm_quote_revise, name='crm_quote_revise'),` | pending | |
| `apps/customer/urls.py:59` | `path('crm/quotes/<int:pk>/accept/', crm_views.crm_quote_accept, name='crm_quote_accept'),` | pending | |
| `apps/customer/urls.py:60` | `path('crm/quotes/<int:pk>/convert/', crm_views.crm_quote_convert, name='crm_quote_convert'),` | pending | |
| `apps/customer/urls.py:63` | `path('', views.CustomerListView.as_view(), name='customer_list'),` | pending | |
| `apps/customer/urls.py:64` | `path(` | pending | |
| `apps/customer/urls.py:68` | `path(` | pending | |
| `apps/customer/urls.py:72` | `path(` | pending | |
| `apps/customer/urls.py:76` | `path('create/', views.CustomerCreateView.as_view(), name='customer_create'),` | pending | |
| `apps/customer/urls.py:77` | `path(` | pending | |
| `apps/customer/urls.py:81` | `path(` | pending | |
| `apps/customer/urls.py:85` | `path(` | pending | |
| `apps/customer/urls.py:89` | `path(` | pending | |
| `apps/customer/urls.py:93` | `path(` | pending | |
| `apps/customer/urls.py:97` | `path(` | pending | |
| `apps/customer/urls.py:101` | `path(` | pending | |
| `apps/customer/urls.py:105` | `path(` | pending | |
| `apps/customer/urls.py:109` | `path('process/import/', views.process_import, name='process_import'),` | pending | |
| `apps/customer/urls.py:110` | `path('import/progress/', views.import_progress, name='import_progress'),` | pending | |
| `apps/customer/urls.py:113` | `path(` | pending | |
| `apps/customer/urls.py:117` | `path('field/', views.customer_field_page, name='customer_field_page'),` | pending | |
| `apps/customer/urls.py:118` | `path('field/list/', views.customer_field_list, name='customer_field_list'),` | pending | |
| `apps/customer/urls.py:119` | `path(` | pending | |
| `apps/customer/urls.py:123` | `path('field/form/', views.customer_field_form, name='customer_field_form'),` | pending | |
| `apps/customer/urls.py:124` | `path(` | pending | |
| `apps/customer/urls.py:128` | `path(` | pending | |
| `apps/customer/urls.py:132` | `path(` | pending | |
| `apps/customer/urls.py:138` | `path(` | pending | |
| `apps/customer/urls.py:142` | `path(` | pending | |
| `apps/customer/urls.py:146` | `path(` | pending | |
| `apps/customer/urls.py:150` | `path(` | pending | |
| `apps/customer/urls.py:154` | `path(` | pending | |
| `apps/customer/urls.py:158` | `path(` | pending | |
| `apps/customer/urls.py:164` | `path('grade/list/', views.customer_grade_list, name='customer_grade_list'),` | pending | |
| `apps/customer/urls.py:165` | `path(` | pending | |
| `apps/customer/urls.py:169` | `path('grade/form/', views.customer_grade_form, name='customer_grade_form'),` | pending | |
| `apps/customer/urls.py:170` | `path(` | pending | |
| `apps/customer/urls.py:174` | `path(` | pending | |
| `apps/customer/urls.py:178` | `path(` | pending | |
| `apps/customer/urls.py:184` | `path(` | pending | |
| `apps/customer/urls.py:188` | `path(` | pending | |
| `apps/customer/urls.py:192` | `path(` | pending | |
| `apps/customer/urls.py:196` | `path(` | pending | |
| `apps/customer/urls.py:200` | `path(` | pending | |
| `apps/customer/urls.py:204` | `path(` | pending | |
| `apps/customer/urls.py:208` | `path('intent/update-sort/<int:pk>/',` | pending | |
| `apps/customer/urls.py:211` | `path('intent/batch-update-sort/',` | pending | |
| `apps/customer/urls.py:216` | `path(` | pending | |
| `apps/customer/urls.py:220` | `path(` | pending | |
| `apps/customer/urls.py:224` | `path(` | pending | |
| `apps/customer/urls.py:228` | `path(` | pending | |
| `apps/customer/urls.py:232` | `path(` | pending | |
| `apps/customer/urls.py:236` | `path(` | pending | |
| `apps/customer/urls.py:240` | `path(` | pending | |
| `apps/customer/urls.py:244` | `path(` | pending | |
| `apps/customer/urls.py:250` | `path('order/field/list/', views.order_field_list, name='order_field_list'),` | pending | |
| `apps/customer/urls.py:251` | `path(` | pending | |
| `apps/customer/urls.py:255` | `path('order/field/form/', views.order_field_form, name='order_field_form'),` | pending | |
| `apps/customer/urls.py:256` | `path(` | pending | |
| `apps/customer/urls.py:260` | `path(` | pending | |
| `apps/customer/urls.py:264` | `path(` | pending | |
| `apps/customer/urls.py:268` | `path('order/field/sync/', views.order_field_sync, name='order_field_sync'),` | pending | |
| `apps/customer/urls.py:271` | `path(` | pending | |
| `apps/customer/urls.py:275` | `path(` | pending | |
| `apps/customer/urls.py:279` | `path(` | pending | |
| `apps/customer/urls.py:283` | `path(` | pending | |
| `apps/customer/urls.py:287` | `path(` | pending | |
| `apps/customer/urls.py:291` | `path(` | pending | |
| `apps/customer/urls.py:295` | `path(` | pending | |
| `apps/customer/urls.py:299` | `path(` | pending | |
| `apps/customer/urls.py:303` | `path(` | pending | |
| `apps/customer/urls.py:307` | `path(` | pending | |
| `apps/customer/urls.py:311` | `path(` | pending | |
| `apps/customer/urls.py:315` | `path(` | pending | |
| `apps/customer/urls.py:319` | `path(` | pending | |
| `apps/customer/urls.py:325` | `path(` | pending | |
| `apps/customer/urls.py:329` | `path(` | pending | |
| `apps/customer/urls.py:333` | `path(` | pending | |
| `apps/customer/urls.py:337` | `path(` | pending | |
| `apps/customer/urls.py:341` | `path(` | pending | |
| `apps/customer/urls.py:345` | `path(` | pending | |
| `apps/customer/urls.py:349` | `path('spider_task/batch/delete/',` | pending | |
| `apps/customer/urls.py:354` | `path(` | pending | |
| `apps/customer/urls.py:358` | `path(` | pending | |
| `apps/customer/urls.py:364` | `path(` | pending | |
| `apps/customer/urls.py:368` | `path(` | pending | |
| `apps/customer/urls.py:372` | `path(` | pending | |
| `apps/customer/urls.py:376` | `path(` | pending | |
| `apps/customer/urls.py:380` | `path(` | pending | |
| `apps/customer/urls.py:384` | `path(` | pending | |
| `apps/customer/urls.py:388` | `path(` | pending | |
| `apps/customer/urls.py:392` | `path(` | pending | |
| `apps/customer/urls.py:398` | `path(` | pending | |
| `apps/customer/urls.py:402` | `path(` | pending | |
| `apps/customer/urls.py:408` | `path(` | pending | |
| `apps/customer/urls.py:412` | `path(` | pending | |
| `apps/customer/urls.py:416` | `path(` | pending | |
| `apps/customer/urls.py:420` | `path(` | pending | |
| `apps/customer/urls.py:426` | `path(` | pending | |
| `apps/customer/urls.py:430` | `path(` | pending | |
| `apps/customer/urls.py:434` | `path('contract/generate_number/',` | pending | |
| `apps/customer/urls.py:437` | `path('contract/list/<int:customer_id>/',` | pending | |
| `apps/customer/urls.py:442` | `path(` | pending | |
| `apps/customer/urls.py:446` | `path(` | pending | |
| `apps/customer/urls.py:450` | `path('sip/call/', views.sip_call, name='sip_call'),` | pending | |
| `apps/customer/urls.py:451` | `path(` | pending | |
| `apps/customer/urls.py:457` | `path('ai/classify/<int:customer_id>/',` | pending | |
| `apps/customer/urls.py:460` | `path(` | pending | |
| `apps/customer/urls.py:464` | `path('ai/crm-query/', ai_views.crm_natural_language_query, name='crm_natural_language_query'),` | pending | |
| `apps/customer/urls.py:467` | `path('select/', views.CustomerSelectView.as_view(), name='customer_select'),` | pending | |
| `apps/customer/urls.py:470` | `path(` | pending | |
| `apps/customer/urls.py:474` | `path(` | pending | |
| `apps/customer/urls.py:480` | `path(` | pending | |
| `apps/customer/urls.py:486` | `path(` | pending | |
| `apps/customer/urls.py:492` | `path(` | pending | |
| `apps/customer/urls.py:498` | `path(` | pending | |
| `apps/customer/urls.py:504` | `path(` | pending | |
| `apps/customer/urls.py:512` | `path('employee_list/', views.get_employee_list, name='employee_list'),` | pending | |
