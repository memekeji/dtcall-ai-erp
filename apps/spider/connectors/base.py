from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Mapping


class ConnectorError(Exception):
    """Base error raised by source connectors."""

    retryable = False


class RetryableSourceError(ConnectorError):
    retryable = True


class SourceRateLimited(RetryableSourceError):
    def __init__(self, message: str, *, retry_after: str | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class SourceAccessRestricted(ConnectorError):
    pass


class InvalidSourceData(ConnectorError):
    pass


class ConnectorDisabled(ConnectorError):
    pass


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType(
            {str(key): _freeze(item) for key, item in value.items()}
        )
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_freeze(item) for item in value)
    if isinstance(value, bytearray):
        return bytes(value)
    if value is None or isinstance(
        value,
        (bool, int, float, str, bytes, date, datetime, Decimal),
    ):
        return value
    raise TypeError(f"unsupported mutable value type: {type(value).__name__}")


@dataclass(frozen=True, kw_only=True)
class _SourceObservation:
    source_key: str
    source_url: str
    observed_at: datetime
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.source_key, str) or not self.source_key.strip():
            raise ValueError("source_key is required")
        if not isinstance(self.source_url, str) or not self.source_url.strip():
            raise ValueError("source_url is required")
        if not isinstance(self.observed_at, datetime):
            raise TypeError("observed_at must be a datetime")
        if not isinstance(self.metadata, Mapping):
            raise TypeError("metadata must be a mapping")
        object.__setattr__(self, "source_key", self.source_key.strip())
        object.__setattr__(self, "source_url", self.source_url.strip())
        object.__setattr__(self, "metadata", _freeze(self.metadata))


@dataclass(frozen=True, kw_only=True)
class DiscoveredCandidate(_SourceObservation):
    source_record_key: str = ""


@dataclass(frozen=True, kw_only=True)
class FetchedDocument(_SourceObservation):
    content: bytes = b""
    content_type: str = ""
    content_hash: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.content, (bytes, bytearray)):
            raise TypeError("content must be bytes")
        object.__setattr__(self, "content", bytes(self.content))


@dataclass(frozen=True, kw_only=True)
class FieldCandidate(_SourceObservation):
    field_name: str = ""
    value: Any = None
    evidence_snippet: str = ""
    confidence: float | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        object.__setattr__(self, "value", _freeze(self.value))


@dataclass(frozen=True, kw_only=True)
class ComplianceDeclaration:
    allows_automated_access: bool
    terms_url: str = ""
    note: str = ""


@dataclass(frozen=True, kw_only=True)
class ConnectorCapabilities:
    fields: tuple[str, ...] = ()
    regions: tuple[str, ...] = ()
    refresh_interval_seconds: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "fields", tuple(self.fields))
        object.__setattr__(self, "regions", tuple(self.regions))
        interval = self.refresh_interval_seconds
        if interval is not None and interval < 0:
            raise ValueError("refresh_interval_seconds cannot be negative")


@dataclass(frozen=True, kw_only=True)
class ConnectorHealth:
    available: bool
    detail: str = ""
    checked_at: datetime | None = None


class Connector(ABC):
    key: str
    enabled: bool
    compliance: ComplianceDeclaration

    @abstractmethod
    def discover(
        self,
        spec: Mapping[str, Any],
        cursor: Any = None,
    ) -> tuple[tuple[DiscoveredCandidate, ...], Any]:
        raise NotImplementedError

    @abstractmethod
    def fetch(self, candidate: DiscoveredCandidate) -> FetchedDocument:
        raise NotImplementedError

    @abstractmethod
    def extract(
        self,
        document: FetchedDocument,
    ) -> tuple[FieldCandidate, ...]:
        raise NotImplementedError

    def discover_from_document(
        self,
        document: FetchedDocument,
    ) -> tuple[DiscoveredCandidate, ...]:
        return ()

    @abstractmethod
    def health_check(self) -> ConnectorHealth:
        raise NotImplementedError

    @abstractmethod
    def capabilities(self) -> ConnectorCapabilities:
        raise NotImplementedError
