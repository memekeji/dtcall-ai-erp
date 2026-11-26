from django.urls import include, path


urlpatterns = [
    path('message/', include('apps.message.urls', namespace='message')),
]
