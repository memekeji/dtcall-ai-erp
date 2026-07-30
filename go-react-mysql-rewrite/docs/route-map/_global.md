# Global Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `dtcall/urls.py:19` | `path('setup/database/', database_setup_view, name='database_setup'),` | pending | |
| `dtcall/urls.py:20` | `path('favicon.ico', RedirectView.as_view(url='/static/img/favicon.ico')),` | pending | |
| `dtcall/urls.py:22` | `path('', RedirectView.as_view(url='/user/login/', permanent=False), name='home'),` | pending | |
| `dtcall/urls.py:24` | `path('captcha/', include('captcha.urls')),` | pending | |
| `dtcall/urls.py:25` | `path('get-new-captcha/',` | pending | |
| `dtcall/urls.py:30` | `path('user/', include('apps.user.urls', namespace='user')),  # 用户相关（登录、注册等）` | pending | |
| `dtcall/urls.py:31` | `path('home/', include('apps.home.urls', namespace='home')),  # 首页相关` | pending | |
| `dtcall/urls.py:34` | `path('adm/task/workhour/', RedirectView.as_view(url='/task/workhour/', permanent=True)),` | pending | |
| `dtcall/urls.py:35` | `path('adm/task/workhour/datalist/', RedirectView.as_view(url='/task/workhour/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:36` | `path('adm/task/workhour/add/', RedirectView.as_view(url='/task/workhour/add/', permanent=True)),` | pending | |
| `dtcall/urls.py:37` | `path('adm/task/workhour/edit/<int:workhour_id>/', RedirectView.as_view(url='/task/workhour/edit/%(workhour_id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:38` | `path('adm/task/workhour/delete/<int:workhour_id>/', RedirectView.as_view(url='/task/workhour/delete/%(workhour_id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:39` | `path('adm/task/workhour/stats/', RedirectView.as_view(url='/task/workhour/stats/', permanent=True)),` | pending | |
| `dtcall/urls.py:40` | `path('adm/', RedirectView.as_view(url='/system/', permanent=True)),  # 将adm应用重定向到system应用` | pending | |
| `dtcall/urls.py:41` | `path('oa/', include('apps.oa.urls')),  # OA系统` | pending | |
| `dtcall/urls.py:42` | `# path('', include('apps.department.urls')),  # 部门管理 - 已迁移到adm应用` | pending | |
| `dtcall/urls.py:45` | `path('disk/', include('apps.disk.urls', namespace='disk')),` | pending | |
| `dtcall/urls.py:47` | `path('customer/', include('apps.customer.urls', namespace='customer')),` | pending | |
| `dtcall/urls.py:48` | `path('marketing/', include('apps.marketing.urls', namespace='marketing')),` | pending | |
| `dtcall/urls.py:50` | `path('spider/', include('apps.spider.urls', namespace='spider')),` | pending | |
| `dtcall/urls.py:52` | `path('finance/', include('apps.finance.urls', namespace='finance')),` | pending | |
| `dtcall/urls.py:54` | `path('payroll/', include('apps.payroll.urls', namespace='payroll')),` | pending | |
| `dtcall/urls.py:56` | `path('adm/finance/', include('apps.finance.urls', namespace='adm_finance')),` | pending | |
| `dtcall/urls.py:58` | `path('production/', include('apps.production.urls', namespace='production')),` | pending | |
| `dtcall/urls.py:60` | `path('system/', include('apps.system.urls')),` | pending | |
| `dtcall/urls.py:62` | `path('personal/', include('apps.personal.urls', namespace='personal')),` | pending | |
| `dtcall/urls.py:63` | `path('position/', include('apps.position.urls')),` | pending | |
| `dtcall/urls.py:65` | `path('system/department/', include('apps.department.urls')),` | pending | |
| `dtcall/urls.py:67` | `path('contract/', include('apps.contract.urls', namespace='contract')),` | pending | |
| `dtcall/urls.py:69` | `path('project/', include('apps.project.urls', namespace='project')),` | pending | |
| `dtcall/urls.py:71` | `path('task/', include('apps.task.urls', namespace='task')),` | pending | |
| `dtcall/urls.py:72` | `path('project/task/', include('apps.task.urls', namespace='project_task')),` | pending | |
| `dtcall/urls.py:75` | `path('approval/', include('apps.approval.urls', namespace='approval')),` | pending | |
| `dtcall/urls.py:78` | `path('message/', include('apps.message.urls', namespace='message')),` | pending | |
| `dtcall/urls.py:81` | `path('logout/', admin_views.logout_view, name='logout'),` | pending | |
| `dtcall/urls.py:84` | `path('ai/', include('apps.ai.urls', namespace='ai')),` | pending | |
| `dtcall/urls.py:86` | `path('inventory/', include('apps.inventory.urls', namespace='inventory')),` | pending | |
| `dtcall/urls.py:88` | `path('common/', include('apps.common.urls', namespace='web_common')),` | pending | |
| `dtcall/urls.py:90` | `path('hrbp/', include('apps.hrbp.urls', namespace='hrbp')),` | pending | |
| `dtcall/urls.py:91` | `path('supply-chain/', include('apps.supply_chain.urls', namespace='supply_chain')),` | pending | |
| `dtcall/urls.py:94` | `path('dashboard/', RedirectView.as_view(url='/home/dashboard/', permanent=True)),` | pending | |
| `dtcall/urls.py:95` | `path('dashboard/finance/', RedirectView.as_view(url='/home/dashboard/finance/', permanent=True)),` | pending | |
| `dtcall/urls.py:96` | `path('dashboard/business/', RedirectView.as_view(url='/home/dashboard/business/', permanent=True)),` | pending | |
| `dtcall/urls.py:97` | `path('dashboard/production/', RedirectView.as_view(url='/home/dashboard/production/', permanent=True)),` | pending | |
| `dtcall/urls.py:99` | `path('system/permission/role/', RedirectView.as_view(url='/system/permission/roles/', permanent=True)),` | pending | |
| `dtcall/urls.py:101` | `path('system/permission/roles/', RedirectView.as_view(url='/user/group/', permanent=True)),` | pending | |
| `dtcall/urls.py:103` | `re_path(r'^system/permission/departments/(?P<department_id>\d+)/roles/$', RedirectView.as_view(url='/user/department/%(department_id)s/roles/', permanent=True)),` | pending | |
| `dtcall/urls.py:106` | `path('basedata/', RedirectView.as_view(url='/contract/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:107` | `path('adm/basic/', RedirectView.as_view(url='/contract/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:108` | `path('basedata/contract/', RedirectView.as_view(url='/contract/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:109` | `path('basedata/customer/', RedirectView.as_view(url='/customer/source/', permanent=True)),` | pending | |
| `dtcall/urls.py:110` | `path('basedata/finance/', RedirectView.as_view(url='/finance/expense/', permanent=True)),` | pending | |
| `dtcall/urls.py:111` | `path('basedata/project/', RedirectView.as_view(url='/project/stage/', permanent=True)),` | pending | |
| `dtcall/urls.py:112` | `path('basedata/hr/', RedirectView.as_view(url='/user/employee/', permanent=True)),` | pending | |
| `dtcall/urls.py:115` | `path('hr/', RedirectView.as_view(url='/user/employee/', permanent=True)),` | pending | |
| `dtcall/urls.py:118` | `path('oa/assets/register/', RedirectView.as_view(url='/system/admin_office/asset/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:119` | `path('oa/assets/repair/', RedirectView.as_view(url='/system/admin_office/asset_repair/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:120` | `path('oa/assets/borrow/', RedirectView.as_view(url='/system/admin_office/asset/', permanent=True)),` | pending | |
| `dtcall/urls.py:121` | `path('oa/assets/return/', RedirectView.as_view(url='/system/admin_office/asset/', permanent=True)),` | pending | |
| `dtcall/urls.py:122` | `path('oa/assets/scrap/', RedirectView.as_view(url='/system/admin_office/asset/', permanent=True)),` | pending | |
| `dtcall/urls.py:123` | `path('oa/vehicle/info/', RedirectView.as_view(url='/system/admin_office/vehicle/', permanent=True)),` | pending | |
| `dtcall/urls.py:124` | `path('oa/vehicle/apply/', RedirectView.as_view(url='/system/admin_office/vehicle/', permanent=True)),` | pending | |
| `dtcall/urls.py:125` | `path('oa/vehicle/maintain/', RedirectView.as_view(url='/system/admin_office/vehicle_maintenance/', permanent=True)),` | pending | |
| `dtcall/urls.py:126` | `path('oa/vehicle/dispatch/', RedirectView.as_view(url='/system/admin_office/vehicle/', permanent=True)),` | pending | |
| `dtcall/urls.py:128` | `path('oa/vehicle/fee/', RedirectView.as_view(url='/system/admin_office/vehicle_fee/', permanent=True)),` | pending | |
| `dtcall/urls.py:129` | `path('oa/vehicle/oil/', RedirectView.as_view(url='/system/admin_office/vehicle_oil/', permanent=True)),` | pending | |
| `dtcall/urls.py:131` | `path('oa/vehicle/', RedirectView.as_view(url='/system/admin_office/vehicle/', permanent=True)),` | pending | |
| `dtcall/urls.py:133` | `path('oa/meeting/', RedirectView.as_view(url='/oa/meeting/list/', permanent=True)),` | pending | |
| `dtcall/urls.py:135` | `path('oa/document/', RedirectView.as_view(url='/system/admin_office/document/', permanent=True)),` | pending | |
| `dtcall/urls.py:136` | `path('oa/document/category/', RedirectView.as_view(url='/system/admin_office/document_category/', permanent=True)),` | pending | |
| `dtcall/urls.py:137` | `path('oa/meeting/info/', RedirectView.as_view(url='/system/admin_office/meeting_room/', permanent=True)),` | pending | |
| `dtcall/urls.py:138` | `path('oa/seal/info/', RedirectView.as_view(url='/system/admin_office/seal/', permanent=True)),` | pending | |
| `dtcall/urls.py:139` | `path('oa/seal/manage/', RedirectView.as_view(url='/system/admin_office/seal/', permanent=True)),` | pending | |
| `dtcall/urls.py:140` | `path('oa/seal/apply/', RedirectView.as_view(url='/system/admin_office/seal_application/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:141` | `path('oa/seal/record/', RedirectView.as_view(url='/system/admin_office/seal_application/', permanent=True)),` | pending | |
| `dtcall/urls.py:142` | `path('oa/document/info/', RedirectView.as_view(url='/system/admin_office/document/', permanent=True)),` | pending | |
| `dtcall/urls.py:143` | `path('oa/document/draft/', RedirectView.as_view(url='/system/admin_office/document/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:144` | `path('oa/document/check/', RedirectView.as_view(url='/system/admin_office/document/', permanent=True)),` | pending | |
| `dtcall/urls.py:145` | `path('oa/document/publish/', RedirectView.as_view(url='/system/admin_office/document/', permanent=True)),` | pending | |
| `dtcall/urls.py:146` | `path('oa/document/view/', RedirectView.as_view(url='/system/admin_office/document/', permanent=True)),` | pending | |
| `dtcall/urls.py:149` | `path('adm/log/', RedirectView.as_view(url='/system/log/', permanent=True)),` | pending | |
| `dtcall/urls.py:150` | `path('adm/config/', RedirectView.as_view(url='/system/config/', permanent=True)),` | pending | |
| `dtcall/urls.py:153` | `path('adm/basedata/hr/care/', RedirectView.as_view(url='/basedata/hr/care/', permanent=True)),` | pending | |
| `dtcall/urls.py:156` | `path('adm/rewardpunish/', RedirectView.as_view(url='/user/reward-punishment/', permanent=True)),` | pending | |
| `dtcall/urls.py:159` | `path('adm/care/', RedirectView.as_view(url='/user/employee-care/', permanent=True)),` | pending | |
| `dtcall/urls.py:162` | `path('adm/basedata/admin/assetcategory/', RedirectView.as_view(url='/system/admin_office/asset/', permanent=True)),` | pending | |
| `dtcall/urls.py:163` | `path('adm/basedata/admin/assetbrand/', RedirectView.as_view(url='/system/admin_office/asset/', permanent=True)),` | pending | |
| `dtcall/urls.py:164` | `path('adm/basedata/admin/assetunit/', RedirectView.as_view(url='/system/admin_office/asset/', permanent=True)),` | pending | |
| `dtcall/urls.py:165` | `path('adm/basedata/admin/carfee/', RedirectView.as_view(url='/system/admin_office/vehicle_fee/', permanent=True)),` | pending | |
| `dtcall/urls.py:166` | `path('adm/basedata/admin/notice/', RedirectView.as_view(url='/system/admin_office/notice/', permanent=True)),` | pending | |
| `dtcall/urls.py:169` | `path('system/notice/', RedirectView.as_view(url='/system/admin_office/notice/', permanent=True)),` | pending | |
| `dtcall/urls.py:170` | `path('system/assetcategory/', RedirectView.as_view(url='/system/admin_office/asset/', permanent=True)),` | pending | |
| `dtcall/urls.py:171` | `path('system/assetbrand/', RedirectView.as_view(url='/system/admin_office/asset/', permanent=True)),` | pending | |
| `dtcall/urls.py:175` | `path('basedata/contract/category/', RedirectView.as_view(url='/contract/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:176` | `path('basedata/contract/productcategory/', RedirectView.as_view(url='/contract/productcategory/', permanent=True)),` | pending | |
| `dtcall/urls.py:177` | `path('basedata/contract/product/', RedirectView.as_view(url='/contract/product/', permanent=True)),` | pending | |
| `dtcall/urls.py:178` | `path('basedata/contract/service/', RedirectView.as_view(url='/contract/service/', permanent=True)),` | pending | |
| `dtcall/urls.py:179` | `path('basedata/contract/supplier/', RedirectView.as_view(url='/contract/supplier/', permanent=True)),` | pending | |
| `dtcall/urls.py:180` | `path('basedata/contract/purchasecategory/', RedirectView.as_view(url='/contract/purchasecategory/', permanent=True)),` | pending | |
| `dtcall/urls.py:181` | `path('basedata/contract/purchase/', RedirectView.as_view(url='/contract/purchaseitem/', permanent=True)),` | pending | |
| `dtcall/urls.py:184` | `path('basedata/project/stage/', RedirectView.as_view(url='/project/stage/', permanent=True)),` | pending | |
| `dtcall/urls.py:185` | `path('basedata/project/category/', RedirectView.as_view(url='/project/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:186` | `path('basedata/project/worktype/', RedirectView.as_view(url='/project/worktype/', permanent=True)),` | pending | |
| `dtcall/urls.py:187` | `path('adm/basedata/project/stage/', RedirectView.as_view(url='/project/stage/', permanent=True)),` | pending | |
| `dtcall/urls.py:188` | `path('adm/basedata/project/category/', RedirectView.as_view(url='/project/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:189` | `path('adm/basedata/project/worktype/', RedirectView.as_view(url='/project/worktype/', permanent=True)),` | pending | |
| `dtcall/urls.py:192` | `path('adm/task/datalist/', RedirectView.as_view(url='/task/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:195` | `path('personal/log/', RedirectView.as_view(url='/system/log/', permanent=True)),` | pending | |
| `dtcall/urls.py:196` | `path('personal/info/', RedirectView.as_view(url='/personal/workcalendar/', permanent=True)),` | pending | |
| `dtcall/urls.py:197` | `path('personal/setting/', RedirectView.as_view(url='/personal/workcalendar/', permanent=True)),` | pending | |
| `dtcall/urls.py:198` | `path('personal/message/', RedirectView.as_view(url='/message/conversations/page/', permanent=True)),` | pending | |
| `dtcall/urls.py:199` | `path('personal/contacts/', RedirectView.as_view(url='/personal/contact/', permanent=True)),` | pending | |
| `dtcall/urls.py:203` | `path('finance/expense/', RedirectView.as_view(url='/reimbursement/', permanent=True)),` | pending | |
| `dtcall/urls.py:205` | `path('reimbursement/', include('apps.finance.urls', namespace='reimbursement')),` | pending | |
| `dtcall/urls.py:206` | `path('finance/ai_expense_review/', RedirectView.as_view(url='/ai/', permanent=True)),` | pending | |
| `dtcall/urls.py:208` | `path('finance/receive_invoice/', RedirectView.as_view(url='/finance/receiveinvoice/', permanent=True)),` | pending | |
| `dtcall/urls.py:209` | `path('finance/receivable/', RedirectView.as_view(url='/finance/paymentreceive/', permanent=True)),` | pending | |
| `dtcall/urls.py:210` | `path('finance/payable/', RedirectView.as_view(url='/finance/payment/', permanent=True)),` | pending | |
| `dtcall/urls.py:212` | `path('adm/finance/statistics/reimbursement/', RedirectView.as_view(url='/finance/statistics/reimbursement/', permanent=True)),` | pending | |
| `dtcall/urls.py:213` | `path('adm/finance/statistics/invoice/', RedirectView.as_view(url='/finance/statistics/invoice/', permanent=True)),` | pending | |
| `dtcall/urls.py:214` | `path('adm/finance/statistics/receiveinvoice/', RedirectView.as_view(url='/finance/statistics/receiveinvoice/', permanent=True)),` | pending | |
| `dtcall/urls.py:215` | `path('adm/finance/statistics/paymentreceive/', RedirectView.as_view(url='/finance/statistics/paymentreceive/', permanent=True)),` | pending | |
| `dtcall/urls.py:216` | `path('adm/finance/statistics/payment/', RedirectView.as_view(url='/finance/statistics/payment/', permanent=True)),` | pending | |
| `dtcall/urls.py:219` | `path('customer/list/', RedirectView.as_view(url='/customer/', permanent=True)),` | pending | |
| `dtcall/urls.py:220` | `path('customer/order/', RedirectView.as_view(url='/customer/orders/', permanent=True)),` | pending | |
| `dtcall/urls.py:221` | `path('customer/discard/', RedirectView.as_view(url='/customer/abandoned/list/', permanent=True)),` | pending | |
| `dtcall/urls.py:222` | `path('customer/ai_classification/', RedirectView.as_view(url='/customer/public/ai-robot/', permanent=True)),` | pending | |
| `dtcall/urls.py:223` | `path('customer/ai_profile/', RedirectView.as_view(url='/customer/public/ai-robot/', permanent=True)),` | pending | |
| `dtcall/urls.py:224` | `path('adm/customer/opportunity/', RedirectView.as_view(url='/customer/public/list/', permanent=True)),` | pending | |
| `dtcall/urls.py:225` | `path('adm/customer/callrecord/', RedirectView.as_view(url='/customer/callrecord/', permanent=True)),` | pending | |
| `dtcall/urls.py:226` | `path('adm/customer/followup/', RedirectView.as_view(url='/customer/followup/', permanent=True)),` | pending | |
| `dtcall/urls.py:227` | `path('adm/basedata/customer/field/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:228` | `path('adm/basedata/customer/grade/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:229` | `path('adm/basedata/customer/source/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:230` | `path('adm/basedata/customer/intent/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:231` | `path('adm/basedata/customer/follow/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:239` | `path('basedata/public/enterprise/datalist/', RedirectView.as_view(url='/basedata/public/enterprise/', permanent=True)),` | pending | |
| `dtcall/urls.py:240` | `path('basedata/hr/duty/datalist/', RedirectView.as_view(url='/basedata/hr/duty/', permanent=True)),` | pending | |
| `dtcall/urls.py:241` | `path('basedata/hr/level/datalist/', RedirectView.as_view(url='/basedata/hr/level/', permanent=True)),` | pending | |
| `dtcall/urls.py:242` | `path('basedata/hr/care/datalist/', RedirectView.as_view(url='/basedata/hr/care/', permanent=True)),` | pending | |
| `dtcall/urls.py:243` | `path('basedata/hr/reward/datalist/', RedirectView.as_view(url='/basedata/hr/reward/', permanent=True)),` | pending | |
| `dtcall/urls.py:246` | `path('finance/invoice/datalist/', RedirectView.as_view(url='/finance/invoice/', permanent=True)),` | pending | |
| `dtcall/urls.py:247` | `path('finance/receiveinvoice/datalist/', RedirectView.as_view(url='/finance/receiveinvoice/', permanent=True)),` | pending | |
| `dtcall/urls.py:248` | `path('finance/reimbursement/datalist/', RedirectView.as_view(url='/finance/reimbursement/', permanent=True)),` | pending | |
| `dtcall/urls.py:256` | `path('production/baseinfo/datalist/', RedirectView.as_view(url='/production/baseinfo/', permanent=True)),` | pending | |
| `dtcall/urls.py:257` | `path('production/procedure/datalist/', RedirectView.as_view(url='/production/procedure/', permanent=True)),` | pending | |
| `dtcall/urls.py:258` | `path('production/procedureset/datalist/', RedirectView.as_view(url='/production/procedureset/', permanent=True)),` | pending | |
| `dtcall/urls.py:259` | `path('production/bom/datalist/', RedirectView.as_view(url='/production/bom/', permanent=True)),` | pending | |
| `dtcall/urls.py:260` | `path('production/equipment/datalist/', RedirectView.as_view(url='/production/equipment/', permanent=True)),` | pending | |
| `dtcall/urls.py:263` | `path('oa/approval/list/', RedirectView.as_view(url='/approval/pending/', permanent=True)),` | pending | |
| `dtcall/urls.py:266` | `path('adm/project/category/datalist/', RedirectView.as_view(url='/project/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:269` | `path('contract/list/', RedirectView.as_view(url='/contract/sales/', permanent=True)),` | pending | |
| `dtcall/urls.py:270` | `path('contract/template/', RedirectView.as_view(url='/contract/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:271` | `path('contract/audit/', RedirectView.as_view(url='/contract/sales/', permanent=True)),` | pending | |
| `dtcall/urls.py:272` | `path('contract/execution/', RedirectView.as_view(url='/contract/sales/', permanent=True)),` | pending | |
| `dtcall/urls.py:273` | `path('adm/contract/sales/', RedirectView.as_view(url='/contract/sales/', permanent=True)),` | pending | |
| `dtcall/urls.py:274` | `path('adm/contract/sales/add/', RedirectView.as_view(url='/contract/sales/add/', permanent=True)),` | pending | |
| `dtcall/urls.py:275` | `path('adm/contract/sales/view/<int:id>/', RedirectView.as_view(url='/contract/sales/view/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:277` | `path('adm/contract/create/', RedirectView.as_view(url='/contract/sales/add/', permanent=True)),` | pending | |
| `dtcall/urls.py:278` | `path('adm/contract/sales/update/<int:id>/', RedirectView.as_view(url='/contract/sales/update/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:280` | `path('adm/contract/purchase/', RedirectView.as_view(url='/contract/purchase/', permanent=True)),` | pending | |
| `dtcall/urls.py:281` | `path('adm/contract/terminate/', RedirectView.as_view(url='/contract/terminate/', permanent=True)),` | pending | |
| `dtcall/urls.py:282` | `path('adm/contract/cancel/', RedirectView.as_view(url='/contract/cancel/', permanent=True)),` | pending | |
| `dtcall/urls.py:285` | `path('adm/basedata/customer/order/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:288` | `path('customer/datalist/', RedirectView.as_view(url='/customer/', permanent=True)),` | pending | |
| `dtcall/urls.py:289` | `path('customer/contact/datalist/', RedirectView.as_view(url='/customer/contact/', permanent=True)),` | pending | |
| `dtcall/urls.py:290` | `path('customer/address/datalist/', RedirectView.as_view(url='/customer/address/', permanent=True)),` | pending | |
| `dtcall/urls.py:291` | `path('customer/visit/datalist/', RedirectView.as_view(url='/customer/visit/', permanent=True)),` | pending | |
| `dtcall/urls.py:294` | `path('project/task/datalist/', RedirectView.as_view(url='/project/task/', permanent=True)),` | pending | |
| `dtcall/urls.py:295` | `path('oa/meeting/datalist/', RedirectView.as_view(url='/oa/meeting/list/', permanent=True)),` | pending | |
| `dtcall/urls.py:296` | `path('adm/basedata/contract/productcategory/', RedirectView.as_view(url='/contract/productcategory/', permanent=True)),` | pending | |
| `dtcall/urls.py:297` | `path('adm/basedata/contract/product/', RedirectView.as_view(url='/contract/product/', permanent=True)),` | pending | |
| `dtcall/urls.py:298` | `path('adm/basedata/contract/service/', RedirectView.as_view(url='/contract/service/', permanent=True)),` | pending | |
| `dtcall/urls.py:299` | `path('adm/basedata/contract/supplier/', RedirectView.as_view(url='/contract/supplier/', permanent=True)),` | pending | |
| `dtcall/urls.py:300` | `path('adm/basedata/contract/purchase/', RedirectView.as_view(url='/contract/purchaseitem/', permanent=True)),` | pending | |
| `dtcall/urls.py:301` | `path('adm/basedata/contract/purchasecategory/', RedirectView.as_view(url='/contract/purchasecategory/', permanent=True)),` | pending | |
| `dtcall/urls.py:307` | `path('project/task/', RedirectView.as_view(url='/task/', permanent=True)),` | pending | |
| `dtcall/urls.py:308` | `path('project/time/', RedirectView.as_view(url='/task/workhour/', permanent=True)),` | pending | |
| `dtcall/urls.py:309` | `path('project/ai_risk_prediction/', RedirectView.as_view(url='/project/ai/risk-prediction/', permanent=True)),` | pending | |
| `dtcall/urls.py:310` | `path('project/ai_progress_analysis/', RedirectView.as_view(url='/project/ai/risk-prediction/', permanent=True)),` | pending | |
| `dtcall/urls.py:312` | `path('adm/production/procedure/', RedirectView.as_view(url='/production/procedure/', permanent=False)),` | pending | |
| `dtcall/urls.py:313` | `path('adm/production/bom/', RedirectView.as_view(url='/production/bom/', permanent=False)),` | pending | |
| `dtcall/urls.py:314` | `path('adm/production/equipment/', RedirectView.as_view(url='/production/equipment/', permanent=False)),` | pending | |
| `dtcall/urls.py:315` | `path('adm/production/procedureset/', RedirectView.as_view(url='/production/procedureset/', permanent=False)),` | pending | |
| `dtcall/urls.py:316` | `path('adm/production/staff/', RedirectView.as_view(url='/production/staff/', permanent=False)),` | pending | |
| `dtcall/urls.py:317` | `path('adm/production/technology/', RedirectView.as_view(url='/production/technology/', permanent=False)),` | pending | |
| `dtcall/urls.py:318` | `path('adm/production/task/execution/', RedirectView.as_view(url='/production/task/execution/', permanent=False)),` | pending | |
| `dtcall/urls.py:319` | `path('adm/production/quality/', RedirectView.as_view(url='/production/quality/', permanent=False)),` | pending | |
| `dtcall/urls.py:320` | `path('adm/production/monitor/', RedirectView.as_view(url='/production/equipment/monitor/', permanent=False)),` | pending | |
| `dtcall/urls.py:322` | `path('production/monitor/', RedirectView.as_view(url='/production/equipment/monitor/', permanent=True)),` | pending | |
| `dtcall/urls.py:324` | `path('basedata/contract/product/', RedirectView.as_view(url='/contract/product/', permanent=True)),` | pending | |
| `dtcall/urls.py:327` | `re_path(r'^adm/disk/$', RedirectView.as_view(url='/disk/', permanent=True, query_string=True)),` | pending | |
| `dtcall/urls.py:328` | `re_path(r'^adm/disk/(?P<path>.*)$', RedirectView.as_view(url='/disk/%(path)s', permanent=True, query_string=True)),` | pending | |
| `dtcall/urls.py:330` | `path('ai/config/models/', RedirectView.as_view(url='/ai/model-config/list/', permanent=True)),` | pending | |
| `dtcall/urls.py:331` | `re_path(r'^ai/config/models/(?P<pk>\d+)/validate/$', RedirectView.as_view(url='/ai/model-config/validate/%(pk)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:332` | `path('ai/workflow/', RedirectView.as_view(url='/ai/workflow/list/', permanent=True)),` | pending | |
| `dtcall/urls.py:335` | `path('adm/contract/sales/datalist/', RedirectView.as_view(url='/contract/sales/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:336` | `path('adm/contract/purchase/datalist/', RedirectView.as_view(url='/contract/purchase/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:337` | `path('adm/contract/terminate/datalist/', RedirectView.as_view(url='/contract/terminate/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:338` | `path('adm/contract/cancel/datalist/', RedirectView.as_view(url='/contract/cancel/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:341` | `path('adm/project/', RedirectView.as_view(url='/project/', permanent=True)),` | pending | |
| `dtcall/urls.py:342` | `path('adm/project/datalist/', RedirectView.as_view(url='/project/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:343` | `path('adm/project/category/datalist/', RedirectView.as_view(url='/project/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:344` | `path('adm/project/task/', RedirectView.as_view(url='/project/task/', permanent=True)),` | pending | |
| `dtcall/urls.py:345` | `path('adm/project/task/datalist/', RedirectView.as_view(url='/project/task/', permanent=True)),` | pending | |
| `dtcall/urls.py:346` | `path('adm/project/detail/<int:project_id>/', RedirectView.as_view(url='/project/detail/%(project_id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:347` | `path('adm/project/edit/<int:project_id>/', RedirectView.as_view(url='/project/edit/%(project_id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:348` | `path('adm/project/delete/<int:project_id>/', project_views.ProjectDeleteView.as_view(), name='adm_project_delete'),` | pending | |
| `dtcall/urls.py:349` | `path('adm/project/add/', RedirectView.as_view(url='/project/add/', permanent=True, query_string=True)),` | pending | |
| `dtcall/urls.py:350` | `path('adm/project/document/', project_views.ProjectDocumentListView.as_view(), name='adm_project_document'),` | pending | |
| `dtcall/urls.py:351` | `path('adm/project/document/datalist/', project_views.ProjectDocumentListView.as_view(), name='adm_project_document_datalist'),` | pending | |
| `dtcall/urls.py:352` | `path('adm/project/document/add/', project_views.ProjectDocumentAddView.as_view(), name='adm_project_document_add'),` | pending | |
| `dtcall/urls.py:353` | `path('adm/project/document/upload/', project_views.ProjectDocumentUploadView.as_view(), name='adm_project_document_upload'),` | pending | |
| `dtcall/urls.py:354` | `path('adm/project/document/edit/<int:doc_id>/', project_views.ProjectDocumentEditView.as_view(), name='adm_project_document_edit'),` | pending | |
| `dtcall/urls.py:355` | `path('adm/project/document/delete/<int:doc_id>/', project_views.ProjectDocumentDeleteView.as_view(), name='adm_project_document_delete'),` | pending | |
| `dtcall/urls.py:356` | `path('adm/project/document/detail/<int:doc_id>/', project_views.ProjectDocumentDetailView.as_view(), name='adm_project_document_detail'),` | pending | |
| `dtcall/urls.py:360` | `path('adm/task/add/', RedirectView.as_view(url='/task/add/', permanent=True, query_string=True)),` | pending | |
| `dtcall/urls.py:361` | `path('adm/task/edit/<int:task_id>/', RedirectView.as_view(url='/task/edit/%(task_id)s/', permanent=True, query_string=True)),` | pending | |
| `dtcall/urls.py:362` | `path('adm/task/detail/<int:task_id>/', RedirectView.as_view(url='/task/detail/%(task_id)s/', permanent=True, query_string=True)),` | pending | |
| `dtcall/urls.py:365` | `path('adm/production/', RedirectView.as_view(url='/production/', permanent=True)),` | pending | |
| `dtcall/urls.py:366` | `path('adm/production/baseinfo/', RedirectView.as_view(url='/production/baseinfo/', permanent=True)),` | pending | |
| `dtcall/urls.py:367` | `path('adm/production/baseinfo/datalist/', RedirectView.as_view(url='/production/baseinfo/', permanent=True)),` | pending | |
| `dtcall/urls.py:368` | `path('adm/production/procedure/datalist/', RedirectView.as_view(url='/production/procedure/', permanent=True)),` | pending | |
| `dtcall/urls.py:369` | `path('adm/production/procedureset/datalist/', RedirectView.as_view(url='/production/procedureset/', permanent=True)),` | pending | |
| `dtcall/urls.py:370` | `path('adm/production/bom/datalist/', RedirectView.as_view(url='/production/bom/', permanent=True)),` | pending | |
| `dtcall/urls.py:371` | `path('adm/production/equipment/datalist/', RedirectView.as_view(url='/production/equipment/', permanent=True)),` | pending | |
| `dtcall/urls.py:372` | `path('adm/production/technology/datalist/', RedirectView.as_view(url='/production/technology/', permanent=True)),` | pending | |
| `dtcall/urls.py:373` | `path('adm/production/staff/datalist/', RedirectView.as_view(url='/production/staff/', permanent=True)),` | pending | |
| `dtcall/urls.py:374` | `path('adm/production/task/', RedirectView.as_view(url='/production/task/', permanent=False)),` | pending | |
| `dtcall/urls.py:375` | `path('adm/production/task/plan/', RedirectView.as_view(url='/production/task/plan/', permanent=False)),` | pending | |
| `dtcall/urls.py:376` | `path('adm/production/task/execution/', RedirectView.as_view(url='/production/task/execution/', permanent=False)),` | pending | |
| `dtcall/urls.py:377` | `path('adm/production/quality/datalist/', RedirectView.as_view(url='/production/quality/', permanent=True)),` | pending | |
| `dtcall/urls.py:380` | `path('adm/meeting/room/', RedirectView.as_view(url='/system/admin_office/meeting_room/', permanent=True)),` | pending | |
| `dtcall/urls.py:381` | `path('adm/meeting/room/add/', RedirectView.as_view(url='/system/admin_office/meeting_room/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:382` | `path('adm/meeting/room/edit/<int:id>/', RedirectView.as_view(url='/system/admin_office/meeting_room/update/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:383` | `path('adm/meeting/room/delete/<int:id>/', RedirectView.as_view(url='/system/admin_office/meeting_room/delete/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:384` | `path('adm/meeting/reservation/', RedirectView.as_view(url='/system/admin_office/meeting_reservation/', permanent=True)),` | pending | |
| `dtcall/urls.py:385` | `path('adm/meeting/reservation/add/', RedirectView.as_view(url='/system/admin_office/meeting_reservation/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:386` | `path('adm/meeting/reservation/edit/<int:id>/', RedirectView.as_view(url='/system/admin_office/meeting_reservation/update/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:387` | `path('adm/meeting/reservation/view/<int:id>/', RedirectView.as_view(url='/system/admin_office/meeting_reservation/update/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:388` | `path('adm/meeting/reservation/approve/<int:id>/', RedirectView.as_view(url='/system/admin_office/meeting_reservation/approve/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:389` | `path('adm/meeting/reservation/reject/<int:id>/', RedirectView.as_view(url='/system/admin_office/meeting_reservation/reject/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:390` | `path('adm/meeting/reservation/delete/<int:id>/', RedirectView.as_view(url='/system/admin_office/meeting_reservation/delete/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:392` | `path('adm/meeting/', RedirectView.as_view(url='/oa/meeting/', permanent=True)),` | pending | |
| `dtcall/urls.py:393` | `path('adm/meeting/datalist/', RedirectView.as_view(url='/oa/meeting/list/', permanent=True)),` | pending | |
| `dtcall/urls.py:395` | `path('adm/employee_management/', RedirectView.as_view(url='/user/employee/', permanent=True)),` | pending | |
| `dtcall/urls.py:396` | `path('adm/department/', RedirectView.as_view(url='/user/department/', permanent=True)),` | pending | |
| `dtcall/urls.py:397` | `path('adm/position/', RedirectView.as_view(url='/position/', permanent=True)),` | pending | |
| `dtcall/urls.py:399` | `path('adm/seal/', RedirectView.as_view(url='/system/admin_office/seal/', permanent=True)),` | pending | |
| `dtcall/urls.py:400` | `path('adm/seal/add/', RedirectView.as_view(url='/system/admin_office/seal/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:401` | `path('adm/seal/edit/<int:id>/', RedirectView.as_view(url='/system/admin_office/seal/update/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:402` | `path('adm/seal/delete/<int:id>/', RedirectView.as_view(url='/system/admin_office/seal/delete/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:403` | `path('adm/seal/application/', RedirectView.as_view(url='/system/admin_office/seal_application/', permanent=True)),` | pending | |
| `dtcall/urls.py:404` | `path('adm/seal/application/add/', RedirectView.as_view(url='/system/admin_office/seal_application/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:405` | `path('adm/seal/application/edit/<int:id>/', RedirectView.as_view(url='/system/admin_office/seal_application/update/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:406` | `path('adm/seal/application/delete/<int:id>/', RedirectView.as_view(url='/system/admin_office/seal_application/delete/%(id)s/', permanent=True)),` | pending | |
| `dtcall/urls.py:409` | `path('adm/basedata/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:410` | `path('adm/basedata/project/', RedirectView.as_view(url='/basedata/project/', permanent=True)),` | pending | |
| `dtcall/urls.py:411` | `path('adm/basedata/project/datalist/', RedirectView.as_view(url='/basedata/project/', permanent=True)),` | pending | |
| `dtcall/urls.py:412` | `path('adm/basedata/project/category/', RedirectView.as_view(url='/basedata/project/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:413` | `path('adm/basedata/project/category/datalist/', RedirectView.as_view(url='/basedata/project/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:416` | `path('adm/customer/', RedirectView.as_view(url='/customer/', permanent=True)),` | pending | |
| `dtcall/urls.py:417` | `path('adm/customer/spider_task/', RedirectView.as_view(url='/customer/spider_task/', permanent=True)),` | pending | |
| `dtcall/urls.py:418` | `path('adm/customer/spider_task/data/', RedirectView.as_view(url='/customer/spider_task/data/', permanent=True)),` | pending | |
| `dtcall/urls.py:419` | `path('adm/customer/spider_task/create/', RedirectView.as_view(url='/customer/spider_task/create/', permanent=True)),` | pending | |
| `dtcall/urls.py:420` | `path('adm/customer/spider_task/<int:pk>/edit/', RedirectView.as_view(url='/customer/spider_task/%(pk)s/edit/', permanent=True)),` | pending | |
| `dtcall/urls.py:421` | `path('adm/customer/spider_task/<int:pk>/delete/', RedirectView.as_view(url='/customer/spider_task/%(pk)s/delete/', permanent=True)),` | pending | |
| `dtcall/urls.py:422` | `path('adm/customer/spider_task/<int:pk>/action/', RedirectView.as_view(url='/customer/spider_task/%(pk)s/action/', permanent=True)),` | pending | |
| `dtcall/urls.py:423` | `path('adm/customer/list/', RedirectView.as_view(url='/customer/public/list/', permanent=True)),` | pending | |
| `dtcall/urls.py:424` | `path('adm/customer/contact/datalist/', RedirectView.as_view(url='/customer/contact/', permanent=True)),` | pending | |
| `dtcall/urls.py:425` | `path('adm/customer/address/datalist/', RedirectView.as_view(url='/customer/address/', permanent=True)),` | pending | |
| `dtcall/urls.py:426` | `path('adm/customer/visit/datalist/', RedirectView.as_view(url='/customer/visit/', permanent=True)),` | pending | |
| `dtcall/urls.py:429` | `path('adm/contract/', RedirectView.as_view(url='/contract/sales/', permanent=True)),` | pending | |
| `dtcall/urls.py:430` | `path('adm/contract/archive/', RedirectView.as_view(url='/contract/archive/', permanent=True)),` | pending | |
| `dtcall/urls.py:433` | `path('adm/finance/', RedirectView.as_view(url='/finance/', permanent=True)),` | pending | |
| `dtcall/urls.py:434` | `path('adm/finance/invoice/', RedirectView.as_view(url='/finance/invoice/', permanent=True)),` | pending | |
| `dtcall/urls.py:435` | `path('adm/finance/reimbursement/', RedirectView.as_view(url='/finance/reimbursement/', permanent=True)),` | pending | |
| `dtcall/urls.py:436` | `path('adm/finance/payment/', RedirectView.as_view(url='/finance/payment/', permanent=True)),` | pending | |
| `dtcall/urls.py:437` | `path('adm/finance/paymentreceive/', RedirectView.as_view(url='/finance/paymentreceive/', permanent=True)),` | pending | |
| `dtcall/urls.py:438` | `path('adm/finance/reimbursement/datalist/', RedirectView.as_view(url='/finance/reimbursement/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:439` | `path('adm/finance/payment/datalist/', RedirectView.as_view(url='/finance/payment/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:440` | `path('adm/finance/paymentreceive/datalist/', RedirectView.as_view(url='/finance/paymentreceive/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:441` | `path('adm/finance/receiveinvoice/datalist/', RedirectView.as_view(url='/finance/receiveinvoice/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:444` | `path('api/', include('apps.contract.api_urls')),` | pending | |
| `dtcall/urls.py:445` | `path('api/project/', include('apps.project.api_urls')),` | pending | |
| `dtcall/urls.py:447` | `path('api/common/', include('apps.common.urls')),` | pending | |
| `dtcall/urls.py:449` | `path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),` | pending | |
| `dtcall/urls.py:450` | `path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),` | pending | |
| `dtcall/urls.py:451` | `path('api/token/verify/', TokenVerifyView.as_view(), name='token_verify'),` | pending | |
| `dtcall/urls.py:456` | `path('adm/production/process/', RedirectView.as_view(url='/production/process/', permanent=False)),` | pending | |
| `dtcall/urls.py:457` | `path('adm/production/task/plan/', RedirectView.as_view(url='/production/task/plan/', permanent=False)),` | pending | |
| `dtcall/urls.py:462` | `# path('project/task/', RedirectView.as_view(url='/task/', permanent=True)),` | pending | |
| `dtcall/urls.py:465` | `# path('project/time/', RedirectView.as_view(url='/task/', permanent=True)),` | pending | |
| `dtcall/urls.py:468` | `# path('project/ai_progress_analysis/', RedirectView.as_view(url='/project/', permanent=True)),` | pending | |
| `dtcall/urls.py:469` | `# path('project/ai_risk_prediction/', RedirectView.as_view(url='/project/', permanent=True)),` | pending | |
| `dtcall/urls.py:472` | `path('adm/production/quality/', RedirectView.as_view(url='/production/quality/', permanent=True)),` | pending | |
| `dtcall/urls.py:473` | `path('adm/production/equipment/', RedirectView.as_view(url='/production/equipment/', permanent=True)),` | pending | |
| `dtcall/urls.py:475` | `path('adm/production/sop/', RedirectView.as_view(url='/production/sop/', permanent=True)),` | pending | |
| `dtcall/urls.py:476` | `path('adm/production/product/', RedirectView.as_view(url='/basedata/contract/product/', permanent=True)),` | pending | |
| `dtcall/urls.py:477` | `path('adm/production/technology/', RedirectView.as_view(url='/production/technology/', permanent=True)),` | pending | |
| `dtcall/urls.py:480` | `path('adm/oa/', RedirectView.as_view(url='/oa/', permanent=True)),` | pending | |
| `dtcall/urls.py:481` | `path('adm/oa/approval/', RedirectView.as_view(url='/oa/approval/', permanent=True)),` | pending | |
| `dtcall/urls.py:482` | `path('adm/oa/notice/', RedirectView.as_view(url='/oa/notice/', permanent=True)),` | pending | |
| `dtcall/urls.py:485` | `path('adm/finance/budget/', RedirectView.as_view(url='/finance/', permanent=True)),` | pending | |
| `dtcall/urls.py:486` | `path('adm/finance/report/', RedirectView.as_view(url='/finance/', permanent=True)),` | pending | |
| `dtcall/urls.py:489` | `path('adm/customer/contact/', RedirectView.as_view(url='/customer/', permanent=True)),` | pending | |
| `dtcall/urls.py:490` | `path('adm/customer/followup/', RedirectView.as_view(url='/customer/', permanent=True)),` | pending | |
| `dtcall/urls.py:493` | `path('adm/cloud/', RedirectView.as_view(url='/cloud/', permanent=True)),` | pending | |
| `dtcall/urls.py:494` | `path('adm/cloud/file/', RedirectView.as_view(url='/cloud/file/', permanent=True)),` | pending | |
| `dtcall/urls.py:497` | `path('adm/ai/', RedirectView.as_view(url='/ai/', permanent=True)),` | pending | |
| `dtcall/urls.py:498` | `path('adm/ai/chat/', RedirectView.as_view(url='/ai/chat/', permanent=True)),` | pending | |
| `dtcall/urls.py:504` | `path('basedata/datalist/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:505` | `path('basedata/detail/', RedirectView.as_view(url='/basedata/', permanent=True)),` | pending | |
| `dtcall/urls.py:508` | `path('project/detail/', RedirectView.as_view(url='/project/', permanent=True)),` | pending | |
| `dtcall/urls.py:509` | `path('project/task/list/', RedirectView.as_view(url='/project/task/', permanent=True)),` | pending | |
| `dtcall/urls.py:510` | `path('project/task/detail/', RedirectView.as_view(url='/project/task/', permanent=True)),` | pending | |
| `dtcall/urls.py:511` | `path('project/document/list/', RedirectView.as_view(url='/project/document/', permanent=True)),` | pending | |
| `dtcall/urls.py:512` | `path('project/document/detail/', RedirectView.as_view(url='/project/document/', permanent=True)),` | pending | |
| `dtcall/urls.py:515` | `path('production/datalist/', RedirectView.as_view(url='/production/', permanent=True)),` | pending | |
| `dtcall/urls.py:516` | `path('production/detail/', RedirectView.as_view(url='/production/', permanent=True)),` | pending | |
| `dtcall/urls.py:517` | `path('production/procedure/detail/', RedirectView.as_view(url='/production/procedure/', permanent=True)),` | pending | |
| `dtcall/urls.py:520` | `path('customer/list/', RedirectView.as_view(url='/customer/', permanent=True)),` | pending | |
| `dtcall/urls.py:523` | `path('basedata/contract/category/', RedirectView.as_view(url='/contract/category/', permanent=True)),` | pending | |
| `dtcall/urls.py:524` | `path('basedata/contract/productcategory/', RedirectView.as_view(url='/contract/productcategory/', permanent=True)),` | pending | |
| `dtcall/urls.py:525` | `path('basedata/contract/product/', RedirectView.as_view(url='/contract/product/', permanent=True)),` | pending | |
| `dtcall/urls.py:526` | `path('basedata/contract/service/', RedirectView.as_view(url='/contract/service/', permanent=True)),` | pending | |
| `dtcall/urls.py:527` | `path('basedata/contract/supplier/', RedirectView.as_view(url='/contract/supplier/', permanent=True)),` | pending | |
| `dtcall/urls.py:528` | `path('basedata/contract/purchasecategory/', RedirectView.as_view(url='/contract/purchasecategory/', permanent=True)),` | pending | |
| `dtcall/urls.py:529` | `path('basedata/contract/purchase/', RedirectView.as_view(url='/contract/purchaseitem/', permanent=True)),` | pending | |
| `dtcall/urls.py:532` | `path('contract/datalist/', RedirectView.as_view(url='/contract/sales/datalist/', permanent=True)),` | pending | |
| `dtcall/urls.py:533` | `path('contract/detail/', RedirectView.as_view(url='/contract/sales/', permanent=True)),` | pending | |
| `dtcall/urls.py:534` | `path('contract/archive/detail/', RedirectView.as_view(url='/contract/archive/', permanent=True)),` | pending | |
| `dtcall/urls.py:537` | `path('finance/detail/', RedirectView.as_view(url='/finance/', permanent=True)),` | pending | |
| `dtcall/urls.py:538` | `path('finance/invoice/detail/', RedirectView.as_view(url='/finance/invoice/', permanent=True)),` | pending | |
| `dtcall/urls.py:539` | `path('finance/payment/detail/', RedirectView.as_view(url='/finance/payment/', permanent=True)),` | pending | |
| `dtcall/urls.py:542` | `path('oa/datalist/', RedirectView.as_view(url='/oa/', permanent=True)),` | pending | |
| `dtcall/urls.py:543` | `path('oa/detail/', RedirectView.as_view(url='/oa/', permanent=True)),` | pending | |
| `dtcall/urls.py:544` | `path('oa/approval/detail/', RedirectView.as_view(url='/oa/approval/', permanent=True)),` | pending | |
| `dtcall/urls.py:545` | `path('oa/meeting/detail/', RedirectView.as_view(url='/oa/meeting/', permanent=True)),` | pending | |
| `dtcall/urls.py:550` | `# path('<path:app>/detail/<path:pk>/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:551` | `# path('<path:app>/info/<path:pk>/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:552` | `# path('<path:app>/edit/<path:pk>/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:553` | `# path('<path:app>/add/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:554` | `# path('<path:app>/delete/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:557` | `# path('<path:app>/save/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:558` | `# path('<path:app>/update/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:559` | `# path('<path:app>/submit/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:560` | `# path('<path:app>/cancel/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:563` | `# path('<path:module>/<path:submodule>/list/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:564` | `# path('<path:module>/<path:submodule>/data/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:565` | `# path('<path:module>/<path:submodule>/manage/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:566` | `# path('<path:module>/<path:submodule>/setting/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:569` | `# path('adm/<path:app>/detail/<path:pk>/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:570` | `# path('adm/<path:app>/info/<path:pk>/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:571` | `# path('adm/<path:app>/edit/<path:pk>/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:572` | `# path('adm/<path:app>/add/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
| `dtcall/urls.py:573` | `# path('adm/<path:app>/delete/', RedirectView.as_view(url='/', permanent=True)),` | pending | |
