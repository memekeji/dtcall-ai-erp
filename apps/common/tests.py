import argparse
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import RequestFactory, SimpleTestCase

from apps.common.management.commands.generate_test_data import (
    Command as GenerateTestDataCommand,
    is_test_database_name,
)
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


class GenerateTestDataArgumentTests(SimpleTestCase):
    def test_data_count_has_no_upper_limit(self):
        parser = argparse.ArgumentParser()
        GenerateTestDataCommand().add_arguments(parser)

        options = parser.parse_args(['--data-count', '501', '--user-count', '501'])

        self.assertEqual(options.data_count, 501)
        self.assertEqual(options.user_count, 501)

    def test_clear_is_rejected_before_database_access(self):
        with self.assertRaisesMessage(CommandError, '--clear 已禁用'):
            GenerateTestDataCommand().handle(data_count=60, user_count=60, clear=True)

    def test_yanshi_is_an_accepted_test_database_marker(self):
        self.assertTrue(is_test_database_name('yanshidtcall'))
        self.assertFalse(is_test_database_name('dtcall'))

