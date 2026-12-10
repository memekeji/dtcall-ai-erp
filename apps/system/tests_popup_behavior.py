from django.http import HttpResponse, HttpResponseRedirect
from django.test import Client, RequestFactory, SimpleTestCase, TestCase

from apps.system.middleware.popup_middleware import PopupRedirectMiddleware


class PopupRedirectMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_popup_form_redirect_returns_close_message_instead_of_list_page(self):
        request = self.factory.post(
            '/system/admin_office/meeting_room/create/',
            HTTP_HOST='testserver',
            HTTP_REFERER='http://testserver/system/admin_office/meeting_room/create/?__dtcall_popup=1',
        )
        middleware = PopupRedirectMiddleware(
            lambda req: HttpResponseRedirect('/system/admin_office/meeting_room/'))

        response = middleware(request)

        self.assertEqual(response.status_code, 200)
        self.assertIn('dtcall-popup-saved', response.content.decode())
        self.assertNotIn('<table', response.content.decode())

    def test_non_popup_redirect_is_unchanged(self):
        request = self.factory.post('/system/admin_office/meeting_room/create/')
        middleware = PopupRedirectMiddleware(
            lambda req: HttpResponseRedirect('/system/admin_office/meeting_room/'))

        response = middleware(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/system/admin_office/meeting_room/')

    def test_cross_origin_popup_referer_does_not_close_window(self):
        request = self.factory.post(
            '/system/admin_office/meeting_room/create/',
            HTTP_HOST='testserver',
            HTTP_REFERER='http://attacker.example/?__dtcall_popup=1',
        )
        middleware = PopupRedirectMiddleware(
            lambda req: HttpResponseRedirect('/system/admin_office/meeting_room/'))

        response = middleware(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/system/admin_office/meeting_room/')

    def test_ajax_redirect_is_not_replaced_with_popup_html(self):
        request = self.factory.post(
            '/system/admin_office/meeting_room/create/',
            HTTP_HOST='testserver',
            HTTP_REFERER='http://testserver/create/?__dtcall_popup=1',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        middleware = PopupRedirectMiddleware(
            lambda req: HttpResponseRedirect('/system/admin_office/meeting_room/'))

        response = middleware(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/system/admin_office/meeting_room/')

    def test_ignores_non_document_and_error_redirects(self):
        from django.contrib import messages
        from django.contrib.messages.storage.cookie import CookieStorage

        for destination, fetch_dest, failed in [
            ('/list/', 'empty', False), ('/list/', 'document', False),
            ('/user/login/', 'iframe', False), ('//example.org/next/', 'iframe', False),
            ('/list/', 'iframe', True),
        ]:
            with self.subTest(destination=destination, fetch_dest=fetch_dest, failed=failed):
                request = self.factory.post('/edit/?__dtcall_popup=1', HTTP_SEC_FETCH_DEST=fetch_dest)
                request._messages = CookieStorage(request)
                if failed:
                    messages.error(request, '保存失败')
                response = PopupRedirectMiddleware(lambda _: HttpResponseRedirect(destination))(request)
                self.assertEqual(response.status_code, 302)

    def test_non_redirect_popup_response_keeps_validation_form_open(self):
        request = self.factory.post(
            '/system/admin_office/meeting_room/create/',
            HTTP_HOST='testserver',
            HTTP_REFERER='http://testserver/create/?__dtcall_popup=1',
        )
        middleware = PopupRedirectMiddleware(lambda req: HttpResponse('invalid form', status=200))

        response = middleware(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'invalid form')


class MeetingRoomPopupFlowTests(TestCase):
    def setUp(self):
        from apps.user.models import Admin
        self.user = Admin.objects.create_superuser(username='popup-admin', password='local-test')
        self.client = Client()
        self.client.force_login(self.user)

    def test_meeting_room_create_redirect_closes_popup_frame(self):
        response = self.client.post(
            '/system/admin_office/meeting_room/create/',
            {
                'name': '回归测试会议室',
                'code': 'POPUP-ROOM',
                'location': '一层',
                'capacity': 12,
                'equipment_list': '白板',
                'description': '弹窗关闭验证',
                'status': 'active',
            },
            HTTP_REFERER='http://testserver/system/admin_office/meeting_room/create/?__dtcall_popup=1',
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'dtcall-popup-saved', response.content)
        self.assertNotIn('会议室列表'.encode('utf-8'), response.content)

    def test_meeting_room_create_without_popup_keeps_normal_redirect(self):
        response = self.client.post(
            '/system/admin_office/meeting_room/create/',
            {
                'name': '普通访问会议室',
                'code': 'NORMAL-ROOM',
                'location': '二层',
                'capacity': 10,
                'status': 'active',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/system/admin_office/meeting_room/')
