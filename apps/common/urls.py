from django.urls import path
from .views import BusinessContextView, DailyQuoteView

app_name = 'common'

urlpatterns = [
    path('daily-quote/', DailyQuoteView.as_view(), name='daily_quote'),
    path('business-context/', BusinessContextView.as_view(), name='business_context'),
]
