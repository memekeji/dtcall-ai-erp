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
