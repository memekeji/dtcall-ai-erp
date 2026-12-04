from django.urls import path

from apps.spider import views


app_name = "spider"

enterprise_dossier_view = views.EnterpriseDossierView.as_view()
enterprise_dossier_view.permission_required = (
    "user.view_customer_detail",
    "user.view_public_customer_detail",
)

urlpatterns = [
    path(
        "dossier/customer/<int:customer_id>/",
        enterprise_dossier_view,
        name="enterprise_dossier",
    ),
    path("", views.TaskListView.as_view(), name="task_list"),
    path("data/", views.TaskListDataView.as_view(), name="task_list_data"),
    path("create/", views.TaskCreateView.as_view(), name="task_create"),
    path("preview/", views.TaskPreviewView.as_view(), name="task_preview"),
    path("<int:pk>/", views.TaskDetailView.as_view(), name="task_detail"),
    path("<int:pk>/status/", views.TaskStatusView.as_view(), name="task_status"),
    path("<int:pk>/cancel/", views.TaskCancelView.as_view(), name="task_cancel"),
    path("<int:pk>/retry/", views.TaskRetryView.as_view(), name="task_retry"),
]

_permissions = {
    'view_spider_task': 'task_list task_list_data task_detail task_status',
    'add_spider_task': 'task_create task_preview',
    'change_spider_task': 'task_retry',
    'delete_spider_task': 'task_cancel',
}
_route_permissions = {name: f'user.{code}' for code, names in _permissions.items() for name in names.split()}
for _route in urlpatterns:
    if _route.name != 'enterprise_dossier':
        _route.callback.permission_required = _route_permissions[_route.name]
