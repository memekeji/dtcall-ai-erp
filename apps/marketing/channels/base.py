from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping

from apps.marketing.models import ChannelCredential


class ChannelCapability(str, Enum):
    HEALTH_CHECK = "health_check"
    SEND = "send"
    WEBHOOK = "webhook"


class DeliveryStatus(str, Enum):
    SCHEDULED = "scheduled"
    SENDING = "sending"
    ACCEPTED = "accepted"
    DELIVERED = "delivered"
    REPLIED = "replied"
    BOUNCED = "bounced"
    FAILED = "failed"
    SUPPRESSED = "suppressed"
    CANCELLED = "cancelled"


class HealthStatus(str, Enum):
    CONFIGURATION_VALID = "configuration_valid"
    LIVE_VERIFIED = "live_verified"
    FAILED = "failed"


class ChannelError(Exception):
    retryable = False

    def __init__(self, message, *, code="channel_error", safe_details=None):
        super().__init__(str(message))
        self.code = str(code)
        self.safe_details = dict(safe_details or {})


class RetryableChannelError(ChannelError):
    retryable = True


class PermanentChannelError(ChannelError):
    retryable = False


class ChannelNotReadyError(PermanentChannelError):
    def __init__(self, message="渠道尚未就绪"):
        super().__init__(message, code="channel_not_ready")


@dataclass(frozen=True)
class SendRequest:
    recipient: str = field(repr=False)
    idempotency_key: str
    text_body: str = field(default="", repr=False)
    subject: str = ""
    html_body: str = field(default="", repr=False)
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    metadata: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self):
        if not self.recipient.strip():
            raise ValueError("recipient cannot be empty")
        if not self.idempotency_key.strip():
            raise ValueError("idempotency_key cannot be empty")

    def __repr__(self):
        return (
            "SendRequest(recipient='<redacted>', "
            f"idempotency_key={self.idempotency_key!r}, subject={self.subject!r})"
        )


@dataclass(frozen=True)
class ProviderResult:
    status: DeliveryStatus
    provider_message_id: str | None = None
    retryable: bool = False
    error_code: str = ""
    error_message: str = ""
    safe_response: Mapping[str, Any] = field(default_factory=dict)

    CONFIRMED_STATUSES = frozenset(
        {
            DeliveryStatus.ACCEPTED,
            DeliveryStatus.DELIVERED,
            DeliveryStatus.REPLIED,
            DeliveryStatus.BOUNCED,
        }
    )

    def __post_init__(self):
        status = DeliveryStatus(self.status)
        object.__setattr__(self, "status", status)
        message_id = str(self.provider_message_id or "").strip()
        if status in self.CONFIRMED_STATUSES and not message_id:
            raise ValueError("provider_message_id is required for confirmed status")
        object.__setattr__(self, "provider_message_id", message_id or None)

    @classmethod
    def accepted(cls, provider_message_id, *, safe_response=None):
        return cls(
            status=DeliveryStatus.ACCEPTED,
            provider_message_id=provider_message_id,
            safe_response=dict(safe_response or {}),
        )

    @classmethod
    def failed(
        cls,
        *,
        error_code,
        error_message,
        retryable,
        safe_response=None,
    ):
        return cls(
            status=DeliveryStatus.FAILED,
            retryable=bool(retryable),
            error_code=str(error_code),
            error_message=str(error_message),
            safe_response=dict(safe_response or {}),
        )


@dataclass(frozen=True)
class HealthCheckResult:
    status: HealthStatus
    message: str
    safe_details: Mapping[str, Any] = field(default_factory=dict)

    @property
    def ready(self):
        return self.status in {
            HealthStatus.CONFIGURATION_VALID,
            HealthStatus.LIVE_VERIFIED,
        }

    @classmethod
    def configuration_valid(cls, message, *, safe_details=None):
        return cls(
            HealthStatus.CONFIGURATION_VALID,
            str(message),
            dict(safe_details or {}),
        )

    @classmethod
    def live_verified(cls, message, *, safe_details=None):
        return cls(
            HealthStatus.LIVE_VERIFIED,
            str(message),
            dict(safe_details or {}),
        )

    @classmethod
    def failed(cls, message, *, safe_details=None):
        return cls(HealthStatus.FAILED, str(message), dict(safe_details or {}))


@dataclass(frozen=True)
class WebhookResult:
    provider_event_id: str
    status: DeliveryStatus
    provider_message_id: str | None = None
    safe_payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.provider_event_id.strip():
            raise ValueError("provider_event_id cannot be empty")
        status = DeliveryStatus(self.status)
        object.__setattr__(self, "status", status)
        message_id = str(self.provider_message_id or "").strip()
        if status in ProviderResult.CONFIRMED_STATUSES and not message_id:
            raise ValueError("provider_message_id is required for confirmed status")
        object.__setattr__(self, "provider_message_id", message_id or None)


class BaseChannelAdapter(ABC):
    adapter_key = ""
    channel = ""
    capabilities = frozenset()

    def __init__(self, *, credential):
        self.credential = credential

    @classmethod
    def validate_credential(cls, credential):
        if credential is None:
            raise ChannelNotReadyError("渠道未配置凭证。")
        if credential.channel != cls.channel:
            raise ChannelNotReadyError("渠道凭证类型与适配器不匹配。")
        if credential.status == ChannelCredential.Status.DISABLED:
            raise ChannelNotReadyError("渠道凭证已禁用。")
        if not str(credential.encrypted_payload or "").strip():
            raise ChannelNotReadyError("渠道凭证内容为空。")

    def require_send_ready(self, *, test_send=False):
        self.validate_credential(self.credential)
        allowed = {ChannelCredential.Status.LIVE_VERIFIED}
        if test_send:
            allowed.add(ChannelCredential.Status.CONFIGURATION_VALID)
        if self.credential.status not in allowed:
            raise ChannelNotReadyError("渠道尚未通过所需的真实验证。")

    @abstractmethod
    def health_check(self):
        raise NotImplementedError

    @abstractmethod
    def send(self, request):
        raise NotImplementedError

    @abstractmethod
    def parse_webhook(self, payload, headers):
        raise NotImplementedError
