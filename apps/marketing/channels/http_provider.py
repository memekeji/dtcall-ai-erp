import copy
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import requests
from django.core.cache import cache

from apps.marketing.channels.base import (
    BaseChannelAdapter,
    ChannelCapability,
    DeliveryStatus,
    HealthCheckResult,
    PermanentChannelError,
    ProviderResult,
    RetryableChannelError,
    WebhookResult,
)
from apps.marketing.services.credentials import (
    CredentialDecryptionError,
    CredentialKeyUnavailable,
    CredentialVault,
    load_credential,
)


PLACEHOLDER = re.compile(r"{{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*}}")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SUPPORTED_METHODS = {"POST", "PUT", "PATCH"}
SUPPORTED_HEALTH_METHODS = {"GET", "HEAD", "POST"}
RESERVED_AUTH_HEADERS = {"content-length", "host"}


@dataclass(frozen=True)
class HTTPProviderSettings:
    endpoint: str
    method: str
    timeout: float
    headers: dict
    request_template: object
    response_id_path: str
    response_status_path: str = ""
    status_mapping: dict = field(default_factory=dict)
    healthcheck_endpoint: str = ""
    healthcheck_method: str = "GET"
    auth_mode: str = "none"
    auth_header: str = ""
    auth_value: str = field(default="", repr=False)
    auth_secret: str = field(default="", repr=False)
    auth_signature_header: str = "X-Signature"
    auth_timestamp_header: str = "X-Timestamp"
    callback_secret: str = field(default="", repr=False)
    callback_signature_header: str = "X-Provider-Signature"
    callback_timestamp_header: str = "X-Provider-Timestamp"
    callback_event_id_path: str = ""
    callback_message_id_path: str = ""
    callback_status_path: str = ""
    callback_tolerance_seconds: int = 300


def _clean_text(value, field_name, *, required=False):
    rendered = str(value or "").strip()
    if required and not rendered:
        raise ValueError(f"{field_name} is required")
    if "\r" in rendered or "\n" in rendered:
        raise ValueError(f"{field_name} contains invalid characters")
    return rendered


def _validated_url(value, field_name, *, required=True):
    rendered = _clean_text(value, field_name, required=required)
    if not rendered:
        return ""
    parsed = urlsplit(rendered)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
        or parsed.scheme not in {"http", "https"}
    ):
        raise ValueError(f"{field_name} must be an absolute HTTP URL")
    if parsed.scheme != "https" and parsed.hostname not in LOCAL_HOSTS:
        raise ValueError(f"{field_name} must use HTTPS")
    return rendered


def _headers(value):
    if not isinstance(value, dict):
        raise ValueError("headers must be an object")
    cleaned = {}
    for raw_name, raw_value in value.items():
        name = _clean_text(raw_name, "header name", required=True)
        if name.lower() in RESERVED_AUTH_HEADERS:
            raise ValueError("reserved header cannot be configured")
        cleaned[name] = _clean_text(raw_value, name)
    return cleaned


def _status_mapping(value):
    if not isinstance(value, dict):
        raise ValueError("status_mapping must be an object")
    mapping = {}
    for raw_key, raw_status in value.items():
        key = _clean_text(raw_key, "provider status", required=True)
        status = DeliveryStatus(str(raw_status).strip().lower())
        mapping[key] = status
    return mapping


def parse_http_provider_settings(payload):
    if not isinstance(payload, dict):
        raise ValueError("credential payload must be an object")
    endpoint = _validated_url(payload.get("endpoint"), "endpoint")
    method = _clean_text(payload.get("method", "POST"), "method").upper()
    if method not in SUPPORTED_METHODS:
        raise ValueError("method must be POST, PUT or PATCH")
    try:
        timeout = float(payload.get("timeout", 15))
    except (TypeError, ValueError) as exc:
        raise ValueError("timeout must be numeric") from exc
    if not 1 <= timeout <= 120:
        raise ValueError("timeout must be between 1 and 120 seconds")

    request_template = payload.get("request_template")
    if not isinstance(request_template, (dict, list)):
        raise ValueError("request_template must be an object or array")
    response_id_path = _clean_text(
        payload.get("response_id_path"),
        "response_id_path",
        required=True,
    )
    response_status_path = _clean_text(
        payload.get("response_status_path"),
        "response_status_path",
    )
    mapping = _status_mapping(payload.get("status_mapping", {}))

    auth_mode = _clean_text(payload.get("auth_mode", "none"), "auth_mode").lower()
    if auth_mode not in {"none", "header", "hmac_sha256"}:
        raise ValueError("unsupported auth_mode")
    auth_header = _clean_text(payload.get("auth_header"), "auth_header")
    auth_value = _clean_text(payload.get("auth_value"), "auth_value")
    auth_secret = str(payload.get("auth_secret") or "")
    if auth_mode == "header" and (not auth_header or not auth_value):
        raise ValueError("header authentication requires auth_header and auth_value")
    if auth_mode == "hmac_sha256" and not auth_secret:
        raise ValueError("HMAC authentication requires auth_secret")

    healthcheck_endpoint = _validated_url(
        payload.get("healthcheck_endpoint"),
        "healthcheck_endpoint",
        required=False,
    )
    healthcheck_method = _clean_text(
        payload.get("healthcheck_method", "GET"),
        "healthcheck_method",
    ).upper()
    if healthcheck_method not in SUPPORTED_HEALTH_METHODS:
        raise ValueError("unsupported healthcheck_method")

    try:
        callback_tolerance = int(payload.get("callback_tolerance_seconds", 300))
    except (TypeError, ValueError) as exc:
        raise ValueError("callback_tolerance_seconds must be an integer") from exc
    if not 30 <= callback_tolerance <= 3600:
        raise ValueError("callback_tolerance_seconds must be between 30 and 3600")

    callback_secret = str(payload.get("callback_secret") or "")
    callback_event_id_path = _clean_text(
        payload.get("callback_event_id_path"),
        "callback_event_id_path",
    )
    callback_message_id_path = _clean_text(
        payload.get("callback_message_id_path"),
        "callback_message_id_path",
    )
    callback_status_path = _clean_text(
        payload.get("callback_status_path"),
        "callback_status_path",
    )
    if callback_secret and not all(
        (
            callback_event_id_path,
            callback_message_id_path,
            callback_status_path,
            mapping,
        )
    ):
        raise ValueError("callback signing requires paths and status_mapping")

    return HTTPProviderSettings(
        endpoint=endpoint,
        method=method,
        timeout=timeout,
        headers=_headers(payload.get("headers", {})),
        request_template=copy.deepcopy(request_template),
        response_id_path=response_id_path,
        response_status_path=response_status_path,
        status_mapping=mapping,
        healthcheck_endpoint=healthcheck_endpoint,
        healthcheck_method=healthcheck_method,
        auth_mode=auth_mode,
        auth_header=auth_header,
        auth_value=auth_value,
        auth_secret=auth_secret,
        auth_signature_header=_clean_text(
            payload.get("auth_signature_header", "X-Signature"),
            "auth_signature_header",
            required=True,
        ),
        auth_timestamp_header=_clean_text(
            payload.get("auth_timestamp_header", "X-Timestamp"),
            "auth_timestamp_header",
            required=True,
        ),
        callback_secret=callback_secret,
        callback_signature_header=_clean_text(
            payload.get("callback_signature_header", "X-Provider-Signature"),
            "callback_signature_header",
            required=True,
        ),
        callback_timestamp_header=_clean_text(
            payload.get("callback_timestamp_header", "X-Provider-Timestamp"),
            "callback_timestamp_header",
            required=True,
        ),
        callback_event_id_path=callback_event_id_path,
        callback_message_id_path=callback_message_id_path,
        callback_status_path=callback_status_path,
        callback_tolerance_seconds=callback_tolerance,
    )


def _canonical_json(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _extract_path(value, path):
    current = value
    for part in str(path or "").split("."):
        if not part:
            raise KeyError(path)
        if isinstance(current, dict):
            current = current[part]
        elif isinstance(current, list) and part.isdigit():
            current = current[int(part)]
        else:
            raise KeyError(path)
    return current


def _render_template(value, context):
    if isinstance(value, dict):
        return {key: _render_template(item, context) for key, item in value.items()}
    if isinstance(value, list):
        return [_render_template(item, context) for item in value]
    if not isinstance(value, str):
        return copy.deepcopy(value)

    exact = PLACEHOLDER.fullmatch(value)
    if exact:
        return copy.deepcopy(_extract_path(context, exact.group(1)))

    def replace(match):
        replacement = _extract_path(context, match.group(1))
        if isinstance(replacement, (dict, list)):
            raise ValueError("structured placeholder must occupy the whole value")
        return str(replacement)

    rendered = PLACEHOLDER.sub(replace, value)
    if "{{" in rendered or "}}" in rendered:
        raise ValueError("invalid or unresolved placeholder")
    return rendered


def _case_insensitive_header(headers, name):
    target = str(name).casefold()
    for key, value in dict(headers or {}).items():
        if str(key).casefold() == target:
            return str(value).strip()
    return ""


def _set_header(headers, name, value):
    target = name.casefold()
    for key in list(headers):
        if key.casefold() == target:
            del headers[key]
    headers[name] = value


class ConfigurableHTTPChannel(BaseChannelAdapter):
    capabilities = frozenset(
        {
            ChannelCapability.HEALTH_CHECK,
            ChannelCapability.SEND,
            ChannelCapability.WEBHOOK,
        }
    )

    def __init__(
        self,
        *,
        credential,
        vault=None,
        http_client=None,
        clock=time.time,
        replay_cache=cache,
    ):
        super().__init__(credential=credential)
        self._vault = vault
        self._http_client = http_client or requests.Session()
        self._clock = clock
        self._replay_cache = replay_cache

    @classmethod
    def validate_credential(cls, credential):
        super().validate_credential(credential)
        if credential.provider != cls.adapter_key:
            raise PermanentChannelError(
                "渠道服务商与 HTTP 适配器不匹配。",
                code="provider_mismatch",
            )

    def _settings(self):
        try:
            vault = self._vault or CredentialVault.from_environment()
            payload = load_credential(self.credential, vault=vault).reveal()
            return parse_http_provider_settings(payload)
        except (CredentialDecryptionError, CredentialKeyUnavailable) as exc:
            raise PermanentChannelError(
                "渠道凭证无法解密。",
                code="provider_credential_unavailable",
            ) from exc
        except (TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "渠道配置无效。",
                code="provider_configuration_invalid",
            ) from exc

    def _auth_headers(self, settings, body):
        headers = dict(settings.headers)
        if settings.auth_mode == "header":
            _set_header(headers, settings.auth_header, settings.auth_value)
        elif settings.auth_mode == "hmac_sha256":
            timestamp = str(int(self._clock()))
            signature = hmac.new(
                settings.auth_secret.encode("utf-8"),
                f"{timestamp}.".encode("ascii") + body,
                hashlib.sha256,
            ).hexdigest()
            _set_header(headers, settings.auth_timestamp_header, timestamp)
            _set_header(headers, settings.auth_signature_header, signature)
        return headers

    def _perform(self, *, settings, method, endpoint, payload=None, headers=None):
        request_headers = headers or self._auth_headers(
            settings,
            b"" if payload is None else _canonical_json(payload),
        )
        kwargs = {
            "headers": request_headers,
            "timeout": settings.timeout,
            "allow_redirects": False,
        }
        if payload is not None:
            kwargs["json"] = payload
        try:
            response = self._http_client.request(method, endpoint, **kwargs)
        except requests.Timeout as exc:
            raise RetryableChannelError(
                "渠道服务商请求超时。",
                code="provider_timeout",
            ) from exc
        except (requests.ConnectionError, requests.RequestException) as exc:
            raise RetryableChannelError(
                "渠道服务商连接暂时不可用。",
                code="provider_connection_failed",
            ) from exc

        status_code = int(response.status_code)
        if status_code == 429:
            raise RetryableChannelError(
                "渠道服务商触发限流。",
                code="provider_rate_limited",
                safe_details={
                    "status_code": status_code,
                    "retry_after": _case_insensitive_header(
                        response.headers,
                        "Retry-After",
                    ),
                },
            )
        if status_code == 408 or status_code >= 500:
            raise RetryableChannelError(
                "渠道服务商暂时不可用。",
                code="provider_temporary_failure",
                safe_details={"status_code": status_code},
            )
        if not 200 <= status_code < 300:
            raise PermanentChannelError(
                "渠道服务商拒绝请求。",
                code="provider_request_rejected",
                safe_details={"status_code": status_code},
            )
        return response

    def health_check(self):
        self.validate_credential(self.credential)
        try:
            settings = self._settings()
            if not settings.healthcheck_endpoint:
                return HealthCheckResult.configuration_valid(
                    "渠道配置有效，但服务商未配置无计费健康检查。",
                    safe_details={"live_verified": False},
                )
            self._perform(
                settings=settings,
                method=settings.healthcheck_method,
                endpoint=settings.healthcheck_endpoint,
            )
        except (PermanentChannelError, RetryableChannelError) as exc:
            return HealthCheckResult.failed(
                str(exc),
                safe_details={"error_code": exc.code, **exc.safe_details},
            )
        return HealthCheckResult.live_verified(
            "渠道服务商健康检查通过。",
            safe_details={"live_verified": True},
        )

    def _request_context(self, request):
        return {
            "recipient": request.recipient,
            "idempotency_key": request.idempotency_key,
            "text_body": request.text_body,
            "subject": request.subject,
            "html_body": request.html_body,
            "metadata": copy.deepcopy(dict(request.metadata)),
        }

    def send(self, request, *, test_send=False):
        self.require_send_ready(test_send=test_send)
        settings = self._settings()
        try:
            payload = _render_template(
                settings.request_template,
                self._request_context(request),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "渠道请求模板无效。",
                code="provider_template_invalid",
            ) from exc

        headers = self._auth_headers(settings, _canonical_json(payload))
        _set_header(headers, "Idempotency-Key", request.idempotency_key)
        response = self._perform(
            settings=settings,
            method=settings.method,
            endpoint=settings.endpoint,
            payload=payload,
            headers=headers,
        )
        try:
            response_payload = response.json()
            provider_message_id = str(
                _extract_path(response_payload, settings.response_id_path)
            ).strip()
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "渠道服务商响应缺少消息标识。",
                code="provider_response_invalid",
                safe_details={"status_code": int(response.status_code)},
            ) from exc
        if not provider_message_id:
            raise PermanentChannelError(
                "渠道服务商响应缺少消息标识。",
                code="provider_response_invalid",
                safe_details={"status_code": int(response.status_code)},
            )

        status = DeliveryStatus.ACCEPTED
        if settings.response_status_path:
            try:
                provider_status = str(
                    _extract_path(response_payload, settings.response_status_path)
                ).strip()
                status = settings.status_mapping[provider_status]
            except (KeyError, TypeError, ValueError) as exc:
                raise PermanentChannelError(
                    "渠道服务商响应状态无法识别。",
                    code="provider_status_unknown",
                ) from exc
            if status == DeliveryStatus.FAILED:
                raise PermanentChannelError(
                    "渠道服务商未接受请求。",
                    code="provider_request_rejected",
                )

        return ProviderResult(
            status=status,
            provider_message_id=provider_message_id,
            safe_response={"status_code": int(response.status_code)},
        )

    def _callback_body(self, payload):
        if isinstance(payload, bytes):
            body = payload
        elif isinstance(payload, str):
            body = payload.encode("utf-8")
        elif isinstance(payload, (dict, list)):
            body = _canonical_json(payload)
        else:
            raise PermanentChannelError(
                "服务商回调正文无效。",
                code="webhook_payload_invalid",
            )
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
            raise PermanentChannelError(
                "服务商回调正文无效。",
                code="webhook_payload_invalid",
            ) from exc
        if not isinstance(parsed, dict):
            raise PermanentChannelError(
                "服务商回调正文无效。",
                code="webhook_payload_invalid",
            )
        return body, parsed

    def _verify_callback(self, body, headers, settings):
        if not settings.callback_secret:
            raise PermanentChannelError(
                "服务商回调密钥未配置。",
                code="webhook_not_configured",
            )
        timestamp_text = _case_insensitive_header(
            headers,
            settings.callback_timestamp_header,
        )
        signature = _case_insensitive_header(
            headers,
            settings.callback_signature_header,
        )
        try:
            timestamp = int(timestamp_text)
        except (TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "服务商回调时间戳无效。",
                code="webhook_timestamp_invalid",
            ) from exc
        if abs(int(self._clock()) - timestamp) > settings.callback_tolerance_seconds:
            raise PermanentChannelError(
                "服务商回调时间戳已过期。",
                code="webhook_timestamp_invalid",
            )

        expected = hmac.new(
            settings.callback_secret.encode("utf-8"),
            f"{timestamp}.".encode("ascii") + body,
            hashlib.sha256,
        ).hexdigest()
        normalized_signature = signature.removeprefix("sha256=")
        if not normalized_signature or not hmac.compare_digest(
            normalized_signature,
            expected,
        ):
            raise PermanentChannelError(
                "服务商回调签名无效。",
                code="webhook_signature_invalid",
            )

        credential_identity = self.credential.pk or hashlib.sha256(
            self.credential.encrypted_payload.encode("utf-8")
        ).hexdigest()
        replay_digest = hashlib.sha256(
            f"{credential_identity}:{timestamp}:{normalized_signature}".encode("utf-8")
        ).hexdigest()
        replay_key = f"marketing:webhook-replay:{replay_digest}"
        if not self._replay_cache.add(
            replay_key,
            True,
            timeout=settings.callback_tolerance_seconds,
        ):
            raise PermanentChannelError(
                "服务商回调已处理。",
                code="webhook_replay",
            )

    def parse_webhook(self, payload, headers):
        self.validate_credential(self.credential)
        settings = self._settings()
        body, parsed = self._callback_body(payload)
        self._verify_callback(body, headers, settings)
        try:
            event_id = str(
                _extract_path(parsed, settings.callback_event_id_path)
            ).strip()
            provider_status = str(
                _extract_path(parsed, settings.callback_status_path)
            ).strip()
            status = settings.status_mapping[provider_status]
            message_id = str(
                _extract_path(parsed, settings.callback_message_id_path)
            ).strip()
        except (KeyError, TypeError, ValueError) as exc:
            raise PermanentChannelError(
                "服务商回调字段或状态无法识别。",
                code="webhook_payload_invalid",
            ) from exc
        if not event_id:
            raise PermanentChannelError(
                "服务商回调缺少事件标识。",
                code="webhook_payload_invalid",
            )
        try:
            return WebhookResult(
                provider_event_id=event_id,
                provider_message_id=message_id or None,
                status=status,
                safe_payload={"provider_status": provider_status},
            )
        except ValueError as exc:
            raise PermanentChannelError(
                "服务商回调缺少消息标识。",
                code="webhook_payload_invalid",
            ) from exc
