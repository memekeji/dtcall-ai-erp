from django.urls import path

from apps.marketing import views


app_name = "marketing"

urlpatterns = [
    path("", views.MarketingWorkbenchView.as_view(), name="dashboard"),
    path(
        "api/dashboard/",
        views.DashboardDataView.as_view(),
        name="dashboard_data",
    ),
    path(
        "api/credentials/",
        views.CredentialListView.as_view(),
        name="credential_list",
    ),
    path(
        "api/credentials/<int:pk>/validate/",
        views.CredentialValidateView.as_view(),
        name="credential_validate",
    ),
    path(
        "api/credentials/<int:pk>/test-send/",
        views.CredentialTestSendView.as_view(),
        name="credential_test_send",
    ),
    path(
        "api/campaigns/",
        views.CampaignListView.as_view(),
        name="campaign_list",
    ),
    path(
        "api/campaigns/<int:pk>/action/",
        views.CampaignActionView.as_view(),
        name="campaign_action",
    ),
]
