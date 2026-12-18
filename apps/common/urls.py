from django.urls import path
from .views import BusinessContextView, DailyQuoteView, custom_field_api, custom_field_workspace

app_name = 'common'

urlpatterns = [
    path('daily-quote/', DailyQuoteView.as_view(), name='daily_quote'),
    path('business-context/', BusinessContextView.as_view(), name='business_context'),
    path('custom-fields/', custom_field_workspace, name='custom_field_workspace'),
    path('custom-fields/api/', custom_field_api, name='custom_field_api'),
]
for _route in urlpatterns:
    if _route.name in {'custom_field_workspace', 'custom_field_api'}:
        _route.callback.permission_required = 'user.manage_custom_fields'
