from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from apps.common.services import CommonService
from apps.common.views_utils import get_pagination_params


class PaginationParameterTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_generic_pagination_recovers_from_invalid_values(self):
        request = self.factory.get('/records/', {'page': 'invalid', 'limit': '0'})

        self.assertEqual(get_pagination_params(request), (1, 20))

    def test_generic_pagination_bounds_page_size(self):
        request = self.factory.get('/records/', {'page': '2', 'limit': '10000'})

        self.assertEqual(get_pagination_params(request), (2, 100))

    @patch('apps.system.config_service.config_service.get_int_config')
    def test_common_page_size_bounds_request_and_config_values(self, get_int_config):
        get_int_config.return_value = 10000
        request = self.factory.get('/records/', {'limit': '10000'})

        self.assertEqual(CommonService.get_page_size(request), 100)

        request = self.factory.get('/records/', {'limit': 'invalid'})
        self.assertEqual(CommonService.get_page_size(request), 100)

