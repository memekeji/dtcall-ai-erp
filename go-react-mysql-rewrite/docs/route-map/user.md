# user Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/user/urls.py:21` | `path('menu/', menu_views.MenuListAPIView.as_view(), name='menu_list'),` | pending | |
| `apps/user/urls.py:22` | `path(` | pending | |
| `apps/user/urls.py:26` | `path(` | pending | |
| `apps/user/urls.py:32` | `path('captcha/', include('captcha.urls')),` | pending | |
| `apps/user/urls.py:35` | `path('employee/', EmployeeListView.as_view(), name='employee_list'),` | pending | |
| `apps/user/urls.py:36` | `path(` | pending | |
| `apps/user/urls.py:40` | `path(` | pending | |
| `apps/user/urls.py:44` | `path(` | pending | |
| `apps/user/urls.py:48` | `path(` | pending | |
| `apps/user/urls.py:54` | `path(` | pending | |
| `apps/user/urls.py:58` | `path(` | pending | |
| `apps/user/urls.py:62` | `path(` | pending | |
| `apps/user/urls.py:68` | `path(` | pending | |
| `apps/user/urls.py:72` | `path(` | pending | |
| `apps/user/urls.py:76` | `path('reward-punishment/<int:pk>/edit/',` | pending | |
| `apps/user/urls.py:79` | `path('reward-punishment/<int:pk>/delete/',` | pending | |
| `apps/user/urls.py:84` | `path(` | pending | |
| `apps/user/urls.py:88` | `path(` | pending | |
| `apps/user/urls.py:92` | `path(` | pending | |
| `apps/user/urls.py:96` | `path(` | pending | |
| `apps/user/urls.py:102` | `path(` | pending | |
| `apps/user/urls.py:106` | `path(` | pending | |
| `apps/user/urls.py:110` | `path('employee-contract/<int:pk>/',` | pending | |
| `apps/user/urls.py:113` | `path('employee-contract/<int:pk>/edit/',` | pending | |
| `apps/user/urls.py:116` | `path('employee-contract/<int:pk>/delete/',` | pending | |
| `apps/user/urls.py:121` | `path('admin/list/', EmployeeListAPIView.as_view(), name='admin_list'),` | pending | |
| `apps/user/urls.py:122` | `path(` | pending | |
| `apps/user/urls.py:126` | `path('admin/create/', EmployeeCreateView.as_view(), name='admin_create'),` | pending | |
| `apps/user/urls.py:127` | `path(` | pending | |
| `apps/user/urls.py:131` | `path('admin/delete/', EmployeeDeleteView.as_view(), name='admin_delete'),` | pending | |
| `apps/user/urls.py:134` | `path(` | pending | |
| `apps/user/urls.py:138` | `path(` | pending | |
| `apps/user/urls.py:143` | `path('department/<int:department_id>/roles/',` | pending | |
| `apps/user/urls.py:146` | `path(` | pending | |
| `apps/user/urls.py:152` | `path('group/', group_views.RoleListView.as_view(), name='group_list'),` | pending | |
| `apps/user/urls.py:153` | `path(` | pending | |
| `apps/user/urls.py:157` | `path(` | pending | |
| `apps/user/urls.py:161` | `path(` | pending | |
| `apps/user/urls.py:165` | `path(` | pending | |
| `apps/user/urls.py:169` | `path(` | pending | |
| `apps/user/urls.py:173` | `path(` | pending | |
| `apps/user/urls.py:178` | `path(` | pending | |
| `apps/user/urls.py:184` | `path('log/', log_views.LogListAPIView.as_view(), name='log_list'),` | pending | |
| `apps/user/urls.py:185` | `path(` | pending | |
| `apps/user/urls.py:191` | `path('admin/index/', lambda request: redirect('/user/employee/')),` | pending | |
| `apps/user/urls.py:194` | `path('login/', admin_views.login_view, name='login'),` | pending | |
| `apps/user/urls.py:195` | `path('login-submit/', admin_views.login_submit, name='login-submit'),` | pending | |
| `apps/user/urls.py:196` | `path('logout/', admin_views.logout_view, name='logout'),` | pending | |
| `apps/user/urls.py:199` | `path('center/', EmployeeCenterView.as_view(), name='employee_center'),` | pending | |
| `apps/user/urls.py:200` | `path(` | pending | |
| `apps/user/urls.py:206` | `path(` | pending | |
| `apps/user/urls.py:210` | `path(` | pending | |
