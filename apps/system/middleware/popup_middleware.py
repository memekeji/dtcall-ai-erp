import json
from html import escape
from urllib.parse import parse_qs, urlsplit

from django.contrib import messages
from django.http import HttpResponse
from django.utils.http import url_has_allowed_host_and_scheme


POPUP_QUERY_PARAMETER = '__dtcall_popup'


class PopupRedirectMiddleware:
    """Close an iframe form after its normal POST/redirect/save flow succeeds."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (request.method != 'POST'
                or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                or response.status_code not in {302, 303}
                or not response.has_header('Location')
                or request.headers.get('Sec-Fetch-Dest') not in (None, 'iframe')
                or not self._is_success_redirect(request, response['Location'])
                or not self._is_popup_submission(request)):
            return response

        destination = escape(response['Location'], quote=True)
        result = HttpResponse(
            '<!doctype html><meta charset="utf-8"><title>保存成功</title>'
            '<script>(function(){'
            f'var destination={self._json_string(response["Location"])};'
            'if(window.parent!==window){'
            'window.parent.postMessage({type:"dtcall-popup-saved"},window.location.origin);'
            '}else{window.location.replace(destination);}'
            '})();</script>'
            f'<a href="{destination}">继续</a>',
            content_type='text/html; charset=utf-8',
        )

        result['Cache-Control'] = 'no-store'
        result['X-Frame-Options'] = 'SAMEORIGIN'
        return result

    @staticmethod
    def _json_string(value):
        return json.dumps(value, ensure_ascii=True).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')

    @staticmethod
    def _is_success_redirect(request, location):
        if not location.startswith('/') or not url_has_allowed_host_and_scheme(location, allowed_hosts=set()):
            return False
        if urlsplit(location).path.rstrip('/') in {'/user/login', '/setup/database', ''}:
            return False
        storage = messages.get_messages(request)
        # Inspect queued feedback without consuming it before the list refresh.
        return not any(message.level >= messages.WARNING for message in getattr(storage, '_queued_messages', ()))

    @staticmethod
    def _is_popup_submission(request):
        if request.GET.get(POPUP_QUERY_PARAMETER) == '1':
            return True
        referer = request.headers.get('Referer', '')
        if not referer:
            return False
        try:
            parsed = urlsplit(referer)
        except ValueError:
            return False
        if parsed.netloc.lower() != request.get_host().lower() or parsed.scheme != request.scheme:
            return False
        return parse_qs(parsed.query).get(POPUP_QUERY_PARAMETER) == ['1']
