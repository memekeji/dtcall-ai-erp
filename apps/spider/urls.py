from django.urls import path

from apps.spider import views


app_name = "spider"

urlpatterns = [
    path("", views.TaskListView.as_view(), name="task_list"),
    path("data/", views.TaskListDataView.as_view(), name="task_list_data"),
    path("create/", views.TaskCreateView.as_view(), name="task_create"),
    path("preview/", views.TaskPreviewView.as_view(), name="task_preview"),
    path("<int:pk>/", views.TaskDetailView.as_view(), name="task_detail"),
    path("<int:pk>/status/", views.TaskStatusView.as_view(), name="task_status"),
    path("<int:pk>/cancel/", views.TaskCancelView.as_view(), name="task_cancel"),
    path("<int:pk>/retry/", views.TaskRetryView.as_view(), name="task_retry"),
]
