from __future__ import annotations

import ipaddress
import socket
import threading
import time
from collections.abc import Callable, Iterable
from datetime import timedelta
from urllib.parse import urlsplit

import httpx

from .base import (
    InvalidSourceData,
    RetryableSourceError,
    SourceAccessRestricted,
    SourceRateLimited,
)


DEFAULT_USER_AGENT = (
    "dtcall-public-source-connector/1.0 "
    "(compliant public-data acquisition)"
)


class SafeHttpClient:
    def __init__(
        self,
        *,
        source_key: str,
        allowed_hostnames: Iterable[str],
        connect_timeout: float = 5.0,
        read_timeout: float = 15.0,
        total_timeout: float = 30.0,
        max_response_bytes: int = 5 * 1024 * 1024,
        minimum_interval_seconds: float = 1.0,
        user_agent: str = DEFAULT_USER_AGENT,
        require_https: bool = True,
        transport: httpx.BaseTransport | Callable | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
        resolver: Callable[[str], Iterable[str]] | None = None,
    ) -> None:
        if not source_key.strip():
            raise ValueError("source_key is required")
        self.source_key = source_key.strip()
        self.allowed_hostnames = frozenset(
            self._normalize_hostname(hostname)
            for hostname in allowed_hostnames
            if hostname and hostname.strip(".")
        )
        if not self.allowed_hostnames:
            raise ValueError("at least one allowed hostname is required")
        if connect_timeout <= 0 or read_timeout <= 0 or total_timeout <= 0:
            raise ValueError("connect, read, and total timeouts must be positive")
        if max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")
        if minimum_interval_seconds < 0:
            raise ValueError("minimum_interval_seconds cannot be negative")
        if not user_agent.strip():
            raise ValueError("user_agent is required")

        self._user_agent = user_agent.strip()
        self._connect_timeout = connect_timeout
        self._read_timeout = read_timeout

        if callable(transport) and not isinstance(
            transport,
            httpx.BaseTransport,
        ):
            transport = httpx.MockTransport(transport)
        timeout = httpx.Timeout(
            connect=connect_timeout,
            read=read_timeout,
            write=read_timeout,
            pool=connect_timeout,
        )
        self._client = httpx.Client(
            headers={"User-Agent": self._user_agent},
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            trust_env=False,
        )
        self.max_response_bytes = max_response_bytes
        self.total_timeout = total_timeout
        self.minimum_interval_seconds = minimum_interval_seconds
        self.require_https = require_https
        self._clock = clock
        self._sleeper = sleeper
        self._resolver = resolver or self._resolve_hostname
        self._last_request_at: float | None = None
        self._rate_limit_lock = threading.Lock()

    def get(
        self,
        url: str,
        *,
        expected_content_types: Iterable[str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        return self.request(
            "GET",
            url,
            expected_content_types=expected_content_types,
            headers=headers,
        )

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params=None,
        content=None,
        data=None,
        json=None,
        classify_status: bool = True,
        expected_content_types: Iterable[str] | None = None,
    ) -> httpx.Response:
        method = str(method or "").upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}:
            raise SourceAccessRestricted("HTTP method is not allowed")
        hostname, resolved_address = self._validate_url(url)
        self._wait_for_source_interval()
        started_at = self._clock()
        request_headers = httpx.Headers(headers)
        request_headers["User-Agent"] = self._user_agent
        request_headers["Host"] = self._build_host_header(url, hostname)
        pinned_url = httpx.URL(url).copy_with(host=resolved_address)
        request = self._client.build_request(
            method,
            pinned_url,
            headers=request_headers,
            params=params,
            content=content,
            data=data,
            json=json,
        )
        request.extensions["sni_hostname"] = hostname
        request.extensions["timeout"] = {
            "connect": min(self._connect_timeout, self.total_timeout),
            "read": min(self._read_timeout, self.total_timeout),
            "write": min(self._read_timeout, self.total_timeout),
            "pool": min(self._connect_timeout, self.total_timeout),
        }
        try:
            response = self._client.send(request, stream=True)
            try:
                if classify_status:
                    self._classify_status(response)
                content = self._read_limited(response, started_at=started_at)
                headers = httpx.Headers(response.headers)
                headers.pop('content-encoding', None)
                headers.pop('transfer-encoding', None)
                headers['content-length'] = str(len(content))
                result = httpx.Response(
                    response.status_code,
                    headers=headers,
                    content=content,
                    request=response.request,
                    extensions=response.extensions,
                )
                result.elapsed = timedelta(seconds=self._clock() - started_at)
            finally:
                response.close()
        except (SourceAccessRestricted, SourceRateLimited, InvalidSourceData):
            raise
        except RetryableSourceError:
            raise
        except httpx.HTTPError as exc:
            raise RetryableSourceError(
                f'{self.source_key} request failed: {exc}'
            ) from exc

        self._reject_access_page(result)
        self._validate_content_type(result, expected_content_types)
        return result

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SafeHttpClient":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def _validate_url(self, url: str) -> tuple[str, str]:
        if not isinstance(url, str) or not url.strip():
            raise SourceAccessRestricted("request URL is required")
        try:
            parsed = urlsplit(url)
            hostname = parsed.hostname
            parsed.port
        except ValueError as exc:
            raise SourceAccessRestricted(f"invalid request URL: {exc}") from exc

        allowed_schemes = {"https"} if self.require_https else {"http", "https"}
        if parsed.scheme.lower() not in allowed_schemes:
            raise SourceAccessRestricted(
                "source URL must use HTTPS"
                if self.require_https
                else "source URL must use HTTP or HTTPS"
            )
        if parsed.username is not None or parsed.password is not None:
            raise SourceAccessRestricted("credentials in source URLs are forbidden")
        if not hostname:
            raise SourceAccessRestricted("source URL hostname is required")

        normalized = self._normalize_hostname(hostname)
        if self._is_private_hostname(normalized):
            raise SourceAccessRestricted("private source hostnames are forbidden")
        if not any(
            normalized == allowed or normalized.endswith(f".{allowed}")
            for allowed in self.allowed_hostnames
        ):
            raise SourceAccessRestricted(
                f'source hostname "{normalized}" is not allowed'
            )
        return normalized, self._validate_resolved_addresses(normalized)

    def _wait_for_source_interval(self) -> None:
        with self._rate_limit_lock:
            now = self._clock()
            if self._last_request_at is not None:
                elapsed = now - self._last_request_at
                remaining = self.minimum_interval_seconds - elapsed
                if remaining > 0:
                    self._sleeper(remaining)
                    now = max(self._clock(), self._last_request_at + remaining)
            self._last_request_at = now

    def _classify_status(self, response: httpx.Response) -> None:
        status = response.status_code
        if status == 408:
            raise RetryableSourceError(
                f"{self.source_key} returned HTTP 408"
            )
        if status == 429:
            raise SourceRateLimited(
                f"{self.source_key} returned HTTP 429",
                retry_after=response.headers.get("retry-after"),
            )
        if status in (401, 403):
            raise SourceAccessRestricted(
                f"{self.source_key} requires authorization or blocks access "
                f"(HTTP {status})"
            )
        if 500 <= status <= 599:
            raise RetryableSourceError(
                f"{self.source_key} returned HTTP {status}"
            )
        if 400 <= status <= 499:
            raise InvalidSourceData(
                f"{self.source_key} returned HTTP {status}"
            )

    def _read_limited(
        self,
        response: httpx.Response,
        *,
        started_at: float,
    ) -> bytes:
        content_length = response.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > self.max_response_bytes:
                    raise InvalidSourceData(
                        f"{self.source_key} response exceeds "
                        f"{self.max_response_bytes} bytes"
                    )
            except ValueError:
                pass

        chunks = []
        size = 0
        for chunk in response.iter_bytes():
            if self._clock() - started_at > self.total_timeout:
                raise RetryableSourceError(
                    f"{self.source_key} response exceeded total timeout"
                )
            size += len(chunk)
            if size > self.max_response_bytes:
                raise InvalidSourceData(
                    f"{self.source_key} response exceeds "
                    f"{self.max_response_bytes} bytes"
                )
            chunks.append(chunk)
        return b"".join(chunks)

    def _reject_access_page(self, response: httpx.Response) -> None:
        content_type = response.headers.get("content-type", "").lower()
        if "html" not in content_type:
            return
        text = response.text.casefold()
        markers = (
            "login required",
            "sign in to continue",
            "access denied",
            "verify you are human",
            "captcha",
            "请输入验证码",
            "安全验证",
            "请先登录",
            "登录后继续",
            "访问受限",
            "访问限制",
        )
        if any(marker in text for marker in markers):
            raise SourceAccessRestricted(
                f"{self.source_key} returned a login, CAPTCHA, or access page"
            )

    def _validate_content_type(
        self,
        response: httpx.Response,
        expected_content_types: Iterable[str] | None,
    ) -> None:
        if expected_content_types is None:
            return
        expected = {
            content_type.casefold().split(";", 1)[0].strip()
            for content_type in expected_content_types
        }
        actual = (
            response.headers.get("content-type", "")
            .casefold()
            .split(";", 1)[0]
            .strip()
        )
        if actual not in expected:
            raise InvalidSourceData(
                f'{self.source_key} returned unexpected content type "{actual}"'
            )

    @staticmethod
    def _normalize_hostname(hostname: str) -> str:
        return hostname.strip().strip(".").casefold().encode("idna").decode("ascii")

    @staticmethod
    def _is_private_hostname(hostname: str) -> bool:
        if hostname == "localhost" or hostname.endswith(".localhost"):
            return True
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            return False
        return not address.is_global

    @staticmethod
    def _resolve_hostname(hostname: str) -> tuple[str, ...]:
        try:
            records = socket.getaddrinfo(
                hostname,
                None,
                type=socket.SOCK_STREAM,
            )
        except OSError as exc:
            raise SourceAccessRestricted(
                f'cannot safely resolve source hostname "{hostname}"'
            ) from exc
        return tuple(dict.fromkeys(record[4][0] for record in records))

    def _validate_resolved_addresses(self, hostname: str) -> str:
        try:
            addresses = tuple(self._resolver(hostname))
        except SourceAccessRestricted:
            raise
        except Exception as exc:
            raise SourceAccessRestricted(
                f'cannot safely resolve source hostname "{hostname}"'
            ) from exc
        if not addresses:
            raise SourceAccessRestricted(
                f'source hostname "{hostname}" did not resolve'
            )
        for raw_address in addresses:
            try:
                address = ipaddress.ip_address(raw_address)
            except ValueError as exc:
                raise SourceAccessRestricted(
                    f'source hostname "{hostname}" resolved invalid address'
                ) from exc
            if not address.is_global:
                raise SourceAccessRestricted(
                    f'source hostname "{hostname}" resolved private address'
                )
        return str(ipaddress.ip_address(addresses[0]))

    @staticmethod
    def _build_host_header(url: str, hostname: str) -> str:
        parsed = urlsplit(url)
        default_port = 443 if parsed.scheme.lower() == "https" else 80
        if parsed.port is None or parsed.port == default_port:
            return hostname
        return f"{hostname}:{parsed.port}"
