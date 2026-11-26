"""Private-deployment channel adapters with explicit provider evidence."""
from dataclasses import asdict, dataclass
from email.message import EmailMessage
import hashlib
import hmac
import json
import smtplib
from uuid import uuid4

import requests


@dataclass(frozen=True)
class ChannelResult:
    success: bool
    status: str
    provider_id: str = ''
    message: str = ''
    retryable: bool = False

    def to_dict(self):
        return asdict(self)


def mask_secret(value):
    value = str(value or '')
    if not value:
        return ''
    if len(value) <= 4:
        return '****'
    return '*' * (len(value) - 4) + value[-4:]


class BaseChannel:
    required = ()

    def __init__(self, config):
        self.config = dict(config or {})

    def readiness(self):
        if not self.config.get('enabled', False):
            return {'state': 'disabled', 'missing': []}
        missing = [name for name in self.required if not self.config.get(name)]
        if missing:
            return {'state': 'blocked', 'missing': missing}
        if self.config.get('last_error'):
            return {'state': 'degraded', 'missing': [], 'message': self.config['last_error']}
        return {'state': 'ready', 'missing': []}

    def public_config(self):
        secret_fields = {'secret', 'password', 'api_key', 'api_secret', 'token'}
        return {key: mask_secret(value) if key in secret_fields else value for key, value in self.config.items()}


class SignedHTTPChannel(BaseChannel):
    required = ('url', 'secret')

    def send(self, payload, *, timeout=10):
        readiness = self.readiness()
        if readiness['state'] != 'ready':
            return ChannelResult(False, readiness['state'], message='渠道尚未就绪')
        body = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')
        signature = hmac.new(self.config['secret'].encode('utf-8'), body, hashlib.sha256).hexdigest()
        try:
            response = requests.post(
                self.config['url'], data=body,
                headers={'Content-Type': 'application/json', 'X-CRM-Signature': signature},
                timeout=timeout,
            )
            response.raise_for_status()
            data = response.json()
        except requests.Timeout:
            return ChannelResult(False, 'timeout', message='供应商响应超时', retryable=True)
        except (requests.ConnectionError, requests.HTTPError, ValueError) as exc:
            retryable = not isinstance(exc, requests.HTTPError) or getattr(exc.response, 'status_code', 500) >= 500
            return ChannelResult(False, 'failed', message=str(exc), retryable=retryable)
        provider_id = str(data.get('provider_id') or data.get('message_id') or '')
        if not provider_id:
            return ChannelResult(False, 'unconfirmed', message='供应商未返回受理编号')
        return ChannelResult(True, 'accepted', provider_id=provider_id, message='供应商已受理')

    def verify_callback(self, raw_body, signature):
        expected = hmac.new(
            self.config.get('secret', '').encode('utf-8'), raw_body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, str(signature or ''))


class SMTPChannel(BaseChannel):
    required = ('host', 'port', 'sender')

    def send(self, *, recipient, subject, content, timeout=10):
        if not str(recipient or '').strip():
            return ChannelResult(False, 'suppressed', message='收件人为空')
        readiness = self.readiness()
        if readiness['state'] != 'ready':
            return ChannelResult(False, readiness['state'], message='邮件渠道尚未就绪')
        message = EmailMessage()
        message_id = f'<crm-{uuid4().hex}@private.local>'
        message['Message-ID'] = message_id
        message['From'] = self.config['sender']
        message['To'] = recipient
        message['Subject'] = subject
        message.set_content(content)
        try:
            with smtplib.SMTP(self.config['host'], int(self.config['port']), timeout=timeout) as server:
                if self.config.get('starttls'):
                    server.starttls()
                if self.config.get('username'):
                    server.login(self.config['username'], self.config.get('password', ''))
                refused = server.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            return ChannelResult(False, 'failed', message=str(exc), retryable=True)
        if refused:
            return ChannelResult(False, 'rejected', message='SMTP 服务器拒绝部分或全部收件人')
        return ChannelResult(True, 'accepted', provider_id=message_id, message='SMTP 服务器已受理')


class SIPChannel(SignedHTTPChannel):
    required = ('url', 'secret')
