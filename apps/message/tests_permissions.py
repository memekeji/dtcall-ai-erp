from unittest.mock import Mock

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate


class MessagePermissionRegressionTests(SimpleTestCase):
    def make_user(self, *permissions):
        return Mock(
            is_authenticated=True,
            is_superuser=False,
            status=1,
            has_perm=lambda permission: permission in permissions,
        )

    def test_message_statistics_requires_its_menu_permission(self):
        from apps.message.views import MessageStatsView

        request = APIRequestFactory().get('/message/stats/')
        force_authenticate(request, user=self.make_user())
        response = MessageStatsView.as_view()(request)
        self.assertEqual(response.status_code, 403)

    def test_card_follow_requires_customer_follow_permission_before_lookup(self):
        from apps.message.card_views import CardActionView

        request = APIRequestFactory().post(
            '/message/card/action/',
            {'action': 'follow', 'module': 'customer', 'item_id': 999999},
            format='json',
        )
        force_authenticate(request, user=self.make_user('message.view_conversation_center'))
        response = CardActionView.as_view()(request)
        self.assertEqual(response.status_code, 403)

    def test_card_action_cannot_bypass_permission_by_spoofing_module(self):
        from apps.message.card_views import CardActionView

        request = APIRequestFactory().post(
            '/message/card/action/',
            {'action': 'follow', 'module': 'unrelated', 'item_id': 999999},
            format='json',
        )
        force_authenticate(request, user=self.make_user('message.view_conversation_center'))
        response = CardActionView.as_view()(request)
        self.assertEqual(response.status_code, 400)

    def test_cross_module_share_requires_conversation_access_and_module_access(self):
        from apps.message.share_views import ShareableContentView

        request = APIRequestFactory().get('/message/share/content/?module=customer')
        force_authenticate(request, user=self.make_user())
        response = ShareableContentView.as_view()(request)
        self.assertEqual(response.status_code, 403)

        request = APIRequestFactory().get('/message/share/content/?module=customer')
        force_authenticate(
            request,
            user=self.make_user('message.view_conversation_center'),
        )
        response = ShareableContentView.as_view()(request)
        self.assertEqual(response.status_code, 403)

    def test_production_statistics_routes_declare_analysis_permission(self):
        routes = (
            'statistics_production_summary', 'statistics_production_trend',
            'statistics_quality', 'statistics_equipment_efficiency',
            'statistics_labor_efficiency', 'statistics_cost',
            'statistics_on_time_delivery', 'statistics_comprehensive_report',
        )
        for name in routes:
            with self.subTest(route=name):
                from apps.production.urls import urlpatterns

                route = next(route for route in urlpatterns if route.name == name)
                self.assertEqual(route.callback.permission_required, 'user.view_performance_analysis')

    @override_settings(ROOT_URLCONF='apps.message.test_urls')
    def test_forbidden_page_renders_without_home_namespace(self):
        from django.test import RequestFactory
        from apps.system.middleware.permission_middleware import permission_popup

        response = permission_popup(RequestFactory().get('/message/stats/'))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, '返回工作台', status_code=403)
