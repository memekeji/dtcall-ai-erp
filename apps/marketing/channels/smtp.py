import hashlib
import smtplib
import socket
import ssl
from contextlib import contextmanager
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime, formataddr, parseaddr

from django.utils import timezone

from apps.marketing.channels.base import (
    BaseChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    PermanentChannelError,
    ProviderResult,
    RetryableChannelError,
)
from apps.marketing.channels.registry import channel_registry
from apps.marketing.models import MarketingJourneyStep
from apps.marketing.services.credentials import (
    CredentialDecryptionError,
    CredentialKeyUnavailable,
    CredentialVault,
    load_credential,
)
from apps.marketing.services.rendering import build_unsubscribe_url


FORBIDDEN_CUSTOM_HEADERS = {
    "bcc",
    "cc",
    "content-transfer-encoding",
    "content-type",
    "date",
    "from",
    "list-unsubscribe",
    "list-unsubscribe-post",
    "message-id",
    "mime-version",
    "reply-to",
    "subject",
    "to",
}


@dataclass(frozen=True)
class SMTPSettings:
    host: str
    port: int
    tls_mode: str
    timeout: float
    sender_email: str
    sender_name: str = ""
    reply_to: str = ""
    unsubscribe_base_url: str = ""
    username: str = field(default="", repr=False)
    password: str = field(default="", repr=False)


def _clean_header(value, field_name, *, required=False):
    rendered = str(value or "").strip()
    if required and not rendered:
        raise ValueError(f"{field_name} is required")
    if "\r" in rendered or "\n" in rendered:
        raise ValueError(f"{field_name} contains invalid characters")
    return rendered


def _clean_email(value, field_name, *, required=False):
    rendered = _clean_header(value, field_name, required=required)
    if not rendered:
        return ""
    display_name, address = parseaddr(rendered)
    if display_name or address != rendered or "@" not in address:
        raise ValueError(f"{field_name} must be a single email address")
    local, domain = address.rsplit("@", 1)
    if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise ValueError(f"{field_name} must be a valid email address")
    return address


def _parse_settings(payload):
    host = _clean_header(payload.get("host"), "host", required=True)
    try:
        port = int(payload.get("port", 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise ValueError("port must be between 1 and 65535")

    tls_mode = str(payload.get("tls_mode", "starttls")).strip().lower()
    if tls_mode not in {"starttls", "ssl", "plain"}:
        raise ValueError("tls_mode must be starttls, ssl or plain")
    if tls_mode == "plain" and not bool(payload.get("allow_insecure", False)):
        raise ValueError("plain SMTP requires allow_insecure=true")

    try:
        timeout = float(payload.get("timeout", 15))
    except (TypeError, ValueError) as exc:
        raise ValueError("timeout must be numeric") from exc
    if not 1 <= timeout <= 120:
        raise ValueError("timeout must be between 1 and 120 seconds")

    username = _clean_header(payload.get("username"), "username")
    password = str(payload.get("password") or "")
    if bool(username) != bool(password):
        raise ValueError("username and password must be configured together")

    sender_email = _clean_email(
        payload.get("sender_email"),
        "sender_email",
        required=True,
    )
    reply_to = _clean_email(payload.get("reply_to"), "reply_to")
    sender_name = _clean_header(payload.get("sender_name"), "sender_name")
    unsubscribe_base_url = str(payload.get("unsubscribe_base_url") or "").strip()
    if not unsubscribe_base_url:
        raise ValueError("unsubscribe_base_url is required")

    return SMTPSettings(
        host=host,
        port=port,
        tls_mode=tls_mode,
        timeout=timeout,
        username=username,
        password=password,
        sender_email=sender_email,
        sender_name=sender_name,
        reply_to=reply_to,
        unsubscribe_base_url=unsubscribe_base_url,
    )


@channel_registry.register
class SMTPChannel(BaseChannelAdapter):
    adapter_key = "smtp"
    channel = MarketingJourneyStep.Channel.EMAIL
    capabilities = frozenset(
        {
            ChannelCapability.HEALTH_CHECK,
            ChannelCapability.SEND,
        }
    )

    def __init__(
        self,
        *,
        credential,
        vault=None,
        smtp_factory=smtplib.SMTP,
        smtp_ssl_factory=smtplib.SMTP_SSL,
        ssl_context_factory=ssl.create_default_context,
    ):
        super().__init__(credential=credential)
        self._vault = vault
        self._smtp_factory = smtp_factory
        self._smtp_ssl_factory = smtp_ssl_factory
        self._ssl_context_factory = ssl_context_factory

    @classmethod
    def validate_credential(cls, credential):
        super().validate_credential(credential)
        if credential.provider != cls.adapter_key:
            raise PermanentChannelError(
                "渠道服务商与 SMTP 适配器不匹配。",
                code="smtp_provider_mismatch",
            )

    def _settings(self):
        try:
            vault = self._vault or CredentialVault.from_environment()
            payload = load_credential(self.credential, vault=vault).reveal()
            return _parse_settings(payload)
        except (CredentialDecryptionError, CredentialKeyUnavailable) as exc:
            raise PermanentChannelError(
                "SMTP 凭证无法解密。",
                code="smtp_credential_unavailable",
            ) from exc
        except (TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "SMTP 配置无效。",
                code="smtp_configuration_invalid",
            ) from exc

    def _connect(self, settings):
        context = self._ssl_context_factory()
        if settings.tls_mode == "ssl":
            return self._smtp_ssl_factory(
                settings.host,
                settings.port,
                timeout=settings.timeout,
                context=context,
            )

        client = self._smtp_factory(
            settings.host,
            settings.port,
            timeout=settings.timeout,
        )
        client.ehlo()
        if settings.tls_mode == "starttls":
            client.starttls(context=context)
            client.ehlo()
        return client

    @staticmethod
    def _authenticate(client, settings):
        if settings.username:
            client.login(settings.username, settings.password)

    @staticmethod
    def _close(client):
        if client is None:
            return
        try:
            client.quit()
        except (OSError, smtplib.SMTPException):
            try:
                client.close()
            except (OSError, smtplib.SMTPException):
                pass

    @contextmanager
    def _session(self, settings):
        client = None
        try:
            client = self._connect(settings)
            self._authenticate(client, settings)
            yield client
        except (PermanentChannelError, RetryableChannelError):
            raise
        except smtplib.SMTPAuthenticationError as exc:
            raise PermanentChannelError(
                "SMTP 认证失败。",
                code="smtp_authentication_failed",
                safe_details={"smtp_code": int(exc.smtp_code)},
            ) from exc
        except smtplib.SMTPNotSupportedError as exc:
            raise PermanentChannelError(
                "SMTP 服务器不支持所需能力。",
                code="smtp_capability_unsupported",
            ) from exc
        except smtplib.SMTPRecipientsRefused as exc:
            self._raise_recipient_error(exc.recipients)
        except smtplib.SMTPResponseException as exc:
            self._raise_response_error(exc.smtp_code)
        except (TimeoutError, socket.timeout) as exc:
            raise RetryableChannelError(
                "SMTP 请求超时。",
                code="smtp_timeout",
            ) from exc
        except (ConnectionError, OSError, smtplib.SMTPServerDisconnected) as exc:
            raise RetryableChannelError(
                "SMTP 连接暂时不可用。",
                code="smtp_connection_failed",
            ) from exc
        except smtplib.SMTPException as exc:
            raise RetryableChannelError(
                "SMTP 协议调用失败。",
                code="smtp_protocol_error",
            ) from exc
        finally:
            self._close(client)

    @staticmethod
    def _raise_response_error(smtp_code):
        code = int(smtp_code or 0)
        error_class = RetryableChannelError if 400 <= code < 500 else PermanentChannelError
        raise error_class(
            "SMTP 服务器拒绝请求。",
            code="smtp_temporary_rejection" if error_class.retryable else "smtp_rejected",
            safe_details={"smtp_code": code},
        )

    @classmethod
    def _raise_recipient_error(cls, recipients):
        response_code = 0
        for response in dict(recipients or {}).values():
            if isinstance(response, (tuple, list)) and response:
                response_code = int(response[0] or 0)
                break
        cls._raise_response_error(response_code)

    def health_check(self):
        self.validate_credential(self.credential)
        try:
            settings = self._settings()
            with self._session(settings) as client:
                code, _ = client.noop()
                if not 200 <= int(code) < 300:
                    self._raise_response_error(code)
        except (PermanentChannelError, RetryableChannelError) as exc:
            return HealthCheckResult.failed(
                str(exc),
                safe_details={"error_code": exc.code, **exc.safe_details},
            )
        return HealthCheckResult.live_verified(
            "SMTP 连接、TLS 和认证验证通过。",
            safe_details={
                "tls_mode": settings.tls_mode,
                "authentication": bool(settings.username),
            },
        )

    @staticmethod
    def _message_id(request, settings):
        digest = hashlib.sha256(request.idempotency_key.encode("utf-8")).hexdigest()
        domain = settings.sender_email.rsplit("@", 1)[1].lower()
        return f"<{digest}@{domain}>"

    @staticmethod
    def _unsubscribe_url(request, settings):
        try:
            campaign_id = request.metadata["campaign_id"]
            audience_member_id = request.metadata["audience_member_id"]
            return build_unsubscribe_url(
                settings.unsubscribe_base_url,
                campaign_id=campaign_id,
                audience_member_id=audience_member_id,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "邮件退订标识配置无效。",
                code="smtp_unsubscribe_invalid",
            ) from exc

    def _build_message(self, request, settings):
        recipient = _clean_email(request.recipient, "recipient", required=True)
        subject = _clean_header(request.subject, "subject", required=True)
        if not request.text_body and not request.html_body:
            raise PermanentChannelError(
                "邮件正文不能为空。",
                code="smtp_body_empty",
            )

        message = EmailMessage(policy=SMTP)
        message["From"] = formataddr((settings.sender_name, settings.sender_email))
        message["To"] = recipient
        message["Subject"] = subject
        message["Date"] = format_datetime(timezone.now())
        message["Message-ID"] = self._message_id(request, settings)
        if settings.reply_to:
            message["Reply-To"] = settings.reply_to

        unsubscribe_url = self._unsubscribe_url(request, settings)
        message["List-Unsubscribe"] = f"<{unsubscribe_url}>"
        message["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"

        for raw_name, raw_value in request.headers.items():
            name = _clean_header(raw_name, "header name", required=True)
            value = _clean_header(raw_value, name)
            if name.lower() in FORBIDDEN_CUSTOM_HEADERS:
                raise PermanentChannelError(
                    "邮件自定义头包含保留字段。",
                    code="smtp_header_forbidden",
                )
            message[name] = value

        text_body = str(request.text_body or "此邮件包含 HTML 内容。")
        message.set_content(text_body)
        if request.html_body:
            message.add_alternative(str(request.html_body), subtype="html")
        return message

    def send(self, request, *, test_send=False):
        self.require_send_ready(test_send=test_send)
        settings = self._settings()
        try:
            message = self._build_message(request, settings)
        except PermanentChannelError:
            raise
        except (TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "邮件地址或头信息无效。",
                code="smtp_message_invalid",
            ) from exc

        with self._session(settings) as client:
            refused = client.send_message(
                message,
                from_addr=settings.sender_email,
                to_addrs=[request.recipient],
            )
            if refused:
                self._raise_recipient_error(refused)

        return ProviderResult.accepted(
            message["Message-ID"],
            safe_response={
                "smtp_accepted": True,
                "tls_mode": settings.tls_mode,
            },
        )

    def parse_webhook(self, payload, headers):
        raise PermanentChannelError(
            "SMTP 渠道不支持 Webhook 解析。",
            code="smtp_webhook_unsupported",
        )
