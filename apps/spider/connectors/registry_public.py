from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup, Tag

from .base import (
    ComplianceDeclaration,
    Connector,
    ConnectorCapabilities,
    ConnectorDisabled,
    ConnectorHealth,
    DiscoveredCandidate,
    FetchedDocument,
    FieldCandidate,
    InvalidSourceData,
    SourceAccessRestricted,
)
from .http import SafeHttpClient
from .registry import ConnectorRegistry


HTML_CONTENT_TYPES = ("text/html", "application/xhtml+xml")
ACCESS_PAGE_MARKERS = (
    "login required",
    "sign in to continue",
    "access denied",
    "restricted access",
    "verify you are human",
    "captcha",
    "请输入验证码",
    "安全验证",
    "人机验证",
    "滑块验证",
    "拖动滑块",
    "checking your browser",
    "check your browser",
    "browser check",
    "浏览器检查",
    "请先登录",
    "登录后继续",
    "访问受限",
    "访问限制",
)
EMAIL_PATTERN = re.compile(
    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,63}",
    re.IGNORECASE,
)
PHONE_PREFIX = r"(?<!\d)(?:\+?86[-\s]?)?"
PHONE_BODY = r"(?:1[3-9](?:[-\s]?\d){9}|0\d{2,3}[-\s]?\d{7,8})(?!\d)"
PHONE_PATTERN = re.compile(PHONE_PREFIX + PHONE_BODY)
CONTACT_LABEL_PATTERN = re.compile(
    r"^(?:(?:公开|项目|招聘|采购)?联系人(?:姓名)?|联系方式)\s*[:：]?\s*",
    re.IGNORECASE,
)


def parse_public_contact(
    values: Mapping[str, str],
    *,
    name_labels: tuple[str, ...],
) -> dict[str, str]:
    def first(*labels: str) -> str:
        for label in labels:
            value = values.get(label, "").strip()
            if value:
                return value
        return ""

    combined = first("公开联系人", "联系方式", *name_labels)
    name_source = first(*name_labels, "公开联系人", "联系方式")
    phone_source = first("联系电话", "电话", "手机", "手机号") or combined
    email_source = first("电子邮箱", "邮箱", "Email", "email") or combined
    phone_match = PHONE_PATTERN.search(phone_source)
    email_match = EMAIL_PATTERN.search(email_source)
    phone = phone_match.group().strip() if phone_match else ""
    email = email_match.group().strip() if email_match else ""

    name = PHONE_PATTERN.sub("", name_source)
    name = EMAIL_PATTERN.sub("", name)
    name = CONTACT_LABEL_PATTERN.sub("", name)
    name = re.split(r"[,，;；|/\n]", name, maxsplit=1)[0]
    name = name.strip(" \t:：,-")
    if not any(character.isalpha() for character in name):
        name = ""
    return {"name": name, "phone": phone, "email": email}


class PublicSourceConnector(Connector):
    allowed_hostnames: tuple[str, ...] = ()
    capability_fields: tuple[str, ...] = ()
    minimum_interval_seconds = 5.0
    refresh_interval_seconds = 86400
    source_terms_note = ""
    source_terms_url = ""

    def __init__(
        self,
        *,
        production_url: str = "",
        access_allowed: bool = False,
        enabled: bool | None = None,
        minimum_interval_seconds: float | None = None,
        transport: httpx.BaseTransport | Callable | None = None,
        resolver: Callable[[str], Iterable[str]] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if type(access_allowed) is not bool:
            raise TypeError("access_allowed must be a bool")
        if enabled is not None and type(enabled) is not bool:
            raise TypeError("enabled must be a bool or None")
        self.production_url = production_url.strip()
        self.allowed_hostnames = tuple(
            hostname.strip().strip(".").casefold()
            for hostname in self.allowed_hostnames
            if hostname and hostname.strip(".")
        )
        if not self.allowed_hostnames:
            raise ValueError("public connector must declare allowed hostnames")
        if minimum_interval_seconds is not None:
            self.minimum_interval_seconds = minimum_interval_seconds
        if self.minimum_interval_seconds < 0:
            raise ValueError("minimum_interval_seconds cannot be negative")

        url_allowed = self._production_url_is_allowed()
        configured_values = (self.production_url, access_allowed, url_allowed)
        live_configured = all(configured_values)
        self.enabled = live_configured and enabled is not False
        self.compliance = ComplianceDeclaration(
            allows_automated_access=access_allowed is True,
            terms_url=self.source_terms_url,
            note=self.source_terms_note,
        )
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._client = SafeHttpClient(
            source_key=self.key,
            allowed_hostnames=self.allowed_hostnames,
            minimum_interval_seconds=self.minimum_interval_seconds,
            transport=transport,
            resolver=resolver,
        )

    def discover(
        self,
        spec: Mapping[str, Any],
        cursor: Any = None,
    ) -> tuple[tuple[DiscoveredCandidate, ...], Any]:
        self._require_live_access()
        source_url = ""
        for field in ("source_url", "url"):
            value = spec.get(field)
            if isinstance(value, str) and value.strip():
                source_url = value.strip()
                break
        source_url = source_url or self.production_url
        if not source_url:
            raise InvalidSourceData(f"{self.key} source URL is required")
        return (self.candidate_from_url(source_url),), None

    def fetch(self, candidate: DiscoveredCandidate) -> FetchedDocument:
        self._require_live_access()
        if candidate.source_key != self.key:
            message = "candidate belongs to a different connector"
            raise InvalidSourceData(message)
        response = self._client.get(
            candidate.source_url,
            expected_content_types=HTML_CONTENT_TYPES,
        )
        observed_at = self._observed_at()
        content = response.content
        return FetchedDocument(
            source_key=self.key,
            source_url=candidate.source_url,
            observed_at=observed_at,
            content=content,
            content_type=response.headers.get("content-type", ""),
            content_hash=hashlib.sha256(content).hexdigest(),
            metadata=candidate.metadata,
        )

    def candidate_from_url(
        self,
        source_url: str,
        *,
        source_record_key: str = "",
        observed_at: datetime | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> DiscoveredCandidate:
        return DiscoveredCandidate(
            source_key=self.key,
            source_url=source_url,
            source_record_key=source_record_key,
            observed_at=observed_at or self._observed_at(),
            metadata=metadata or {},
        )

    def document_from_html(
        self,
        source_url: str,
        content: bytes | str,
        *,
        observed_at: datetime | None = None,
        content_type: str = "text/html; charset=utf-8",
    ) -> FetchedDocument:
        if isinstance(content, str):
            encoded = content.encode("utf-8")
        else:
            encoded = bytes(content)
        return FetchedDocument(
            source_key=self.key,
            source_url=source_url,
            observed_at=observed_at or self._observed_at(),
            content=encoded,
            content_type=content_type,
            content_hash=hashlib.sha256(encoded).hexdigest(),
            metadata={"fixture_parse": True},
        )

    def health_check(self) -> ConnectorHealth:
        disabled_detail = "live disabled; no nationwide coverage claimed"
        detail = (
            "configured public source connector available"
            if self.enabled
            else disabled_detail
        )
        return ConnectorHealth(
            available=self.enabled,
            detail=detail,
            checked_at=self._observed_at(),
        )

    def capabilities(self) -> ConnectorCapabilities:
        return ConnectorCapabilities(
            fields=self.capability_fields,
            regions=(),
            refresh_interval_seconds=self.refresh_interval_seconds,
        )

    def close(self) -> None:
        self._client.close()

    def _require_live_access(self) -> None:
        if not self.enabled or not self.compliance.allows_automated_access:
            raise ConnectorDisabled(
                f"{self.key} live connector requires a configured production "
                "URL "
                "and explicit automated-access permission"
            )

    def _production_url_is_allowed(self) -> bool:
        try:
            parsed = urlsplit(self.production_url)
            hostname = (parsed.hostname or "").strip(".").casefold()
            parsed.port
        except ValueError:
            return False
        return bool(
            parsed.scheme.casefold() == "https"
            and hostname
            and parsed.username is None
            and parsed.password is None
            and any(
                hostname == allowed or hostname.endswith(f".{allowed}")
                for allowed in self.allowed_hostnames
            )
        )

    def _observed_at(self) -> datetime:
        observed_at = self._clock()
        if not isinstance(observed_at, datetime):
            raise TypeError("clock must return a datetime")
        return observed_at

    def _soup(self, document: FetchedDocument) -> BeautifulSoup:
        if document.source_key != self.key:
            message = "document belongs to a different connector"
            raise InvalidSourceData(message)
        media_type = document.content_type.casefold().split(";", 1)[0].strip()
        if media_type not in HTML_CONTENT_TYPES:
            message = f"{document.source_key} cannot parse content type"
            message += f' "{media_type}"'
            raise InvalidSourceData(message)
        soup = BeautifulSoup(document.content, "html.parser")
        text = soup.get_text(" ", strip=True).casefold()
        if any(marker in text for marker in ACCESS_PAGE_MARKERS):
            message = f"{document.source_key} returned a login or CAPTCHA"
            message += " access page"
            raise SourceAccessRestricted(message)
        return soup

    @staticmethod
    def _labeled_values(container: Tag | BeautifulSoup) -> dict[str, str]:
        values: dict[str, str] = {}
        for label in container.find_all("dt"):
            value = label.find_next_sibling("dd")
            if value is not None:
                values.setdefault(
                    label.get_text(" ", strip=True),
                    value.get_text(" ", strip=True),
                )
        for row in container.find_all("tr"):
            cells = row.find_all(("th", "td"))
            if len(cells) >= 2:
                values.setdefault(
                    cells[0].get_text(" ", strip=True),
                    cells[1].get_text(" ", strip=True),
                )
        for node in container.select("[data-field]"):
            key = str(node.get("data-field", "")).strip()
            if key:
                values.setdefault(key, node.get_text(" ", strip=True))
        return values

    @staticmethod
    def _first(values: Mapping[str, str], *labels: str) -> str:
        for label in labels:
            value = values.get(label, "").strip()
            if value:
                return value
        return ""

    def _field_candidates(
        self,
        document: FetchedDocument,
        values: Mapping[str, Any],
        *,
        evidence_snippet: str,
        evidence_values: Mapping[str, Any] | None = None,
        confidence: float = 0.95,
    ) -> tuple[FieldCandidate, ...]:
        candidates = []
        evidence_values = evidence_values or {}
        for field_name, value in values.items():
            if value in (None, "", (), {}):
                continue
            evidence_value = evidence_values.get(field_name, value)
            candidates.append(
                FieldCandidate(
                    source_key=self.key,
                    source_url=document.source_url,
                    observed_at=document.observed_at,
                    field_name=field_name,
                    value=value,
                    evidence_snippet=self._evidence_window(
                        evidence_snippet,
                        evidence_value,
                    ),
                    confidence=confidence,
                )
            )
        return tuple(candidates)

    @classmethod
    def _evidence_window(cls, text: str, value: Any) -> str:
        needles = []
        for needle in cls._evidence_needles(value):
            if needle not in needles and needle.casefold() in text.casefold():
                needles.append(needle)
        if not needles:
            return text[:1000]

        folded = text.casefold()
        window_size = max(80, 1000 // len(needles))
        windows = []
        for needle in needles:
            index = folded.find(needle.casefold())
            context = max(0, (window_size - len(needle)) // 2)
            start = max(0, index - context)
            end = min(len(text), index + len(needle) + context)
            windows.append(text[start:end].strip())
        return " ... ".join(windows)[:1000]

    @classmethod
    def _evidence_needles(cls, value: Any) -> tuple[str, ...]:
        if isinstance(value, Mapping):
            needles = []
            for key, item in value.items():
                if key == "evidence_snippet":
                    continue
                needles.extend(cls._evidence_needles(item))
            return tuple(needles)
        if isinstance(value, (tuple, list)):
            needles = []
            for item in value:
                needles.extend(cls._evidence_needles(item))
            return tuple(needles)
        if value is None:
            return ()
        rendered = str(value).strip()
        return (rendered,) if rendered else ()

    @staticmethod
    def _parse_date(value: str) -> date | None:
        match = re.search(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", value)
        if not match:
            return None
        try:
            return date(*(int(part) for part in match.groups()))
        except ValueError:
            return None


class RegistryPublicConnector(PublicSourceConnector):
    key = "registry-public"
    allowed_hostnames = ("gsxt.gov.cn",)
    minimum_interval_seconds = 10.0
    refresh_interval_seconds = 30 * 86400
    source_terms_url = "https://www.gsxt.gov.cn/"
    source_terms_note = (
        "Only configured public enterprise-registration pages may be accessed "
        "under the source terms; disabled or restricted access does not imply "
        "nationwide coverage."
    )
    capability_fields = (
        "enterprise_name",
        "unified_credit_code",
        "legal_representative",
        "legal_person",
        "registered_capital",
        "establishment_date",
        "address",
        "registered_address",
        "business_scope",
    )

    def extract(self, document: FetchedDocument) -> tuple[FieldCandidate, ...]:
        soup = self._soup(document)
        labeled = self._labeled_values(soup)
        legal_person = self._first(
            labeled,
            "法定代表人",
            "负责人",
            "法人",
        )
        registered_address = self._first(
            labeled,
            "注册地址",
            "住所",
            "地址",
        )
        establishment_date_raw = self._first(
            labeled,
            "成立日期",
            "注册日期",
        )
        values = {
            "enterprise_name": self._first(
                labeled,
                "企业名称",
                "名称",
                "单位名称",
            ),
            "unified_credit_code": self._first(
                labeled,
                "统一社会信用代码",
                "统一社会信用代码/注册号",
                "注册号",
            ),
            "legal_representative": legal_person,
            "legal_person": legal_person,
            "registered_capital": self._first(labeled, "注册资本"),
            "establishment_date": self._parse_date(establishment_date_raw),
            "address": registered_address,
            "registered_address": registered_address,
            "business_scope": self._first(labeled, "经营范围"),
        }
        return self._field_candidates(
            document,
            values,
            evidence_snippet=soup.get_text(" ", strip=True),
            evidence_values={
                "establishment_date": establishment_date_raw,
            },
        )


public_registry = ConnectorRegistry()


def register_public_connector(connector: Connector) -> Connector:
    return public_registry.register(connector)


register_public_connector(RegistryPublicConnector())
