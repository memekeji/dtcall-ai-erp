from unittest.mock import Mock

import requests
from django.test import SimpleTestCase

from apps.spider.spiders.tianyancha_spider import (
    PublicDataAccessError,
    TianyanchaSpider,
)


class TianyanchaSpiderAccessRestrictionTests(SimpleTestCase):
    def response(self, status_code, text=''):
        response = requests.Response()
        response.status_code = status_code
        response._content = text.encode('utf-8')
        response.encoding = 'utf-8'
        response.url = 'https://www.tianyancha.com/search?key=test'
        response.request = requests.Request(
            'GET',
            response.url,
        ).prepare()
        return response

    def test_search_companies_reports_419_as_public_access_error(self):
        spider = TianyanchaSpider.__new__(TianyanchaSpider)
        spider.base_url = 'https://www.tianyancha.com/search'
        spider.session = Mock()
        spider.session.get.return_value = self.response(419, '访问受限')

        with self.assertRaisesRegex(PublicDataAccessError, '419|访问受限'):
            spider.search_companies('信息科技')
