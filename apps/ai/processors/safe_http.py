"""SSRF-resistant HTTP requests for configured AI workflow nodes."""

import ipaddress
import socket
from urllib.parse import urlsplit

from apps.spider.connectors.http import SafeHttpClient


def _assert_public_host(url: str) -> None:
    """解析 URL 中的 hostname，逐一检查解析出的 IP 地址，任一非全局可路由地址则拒绝。"""
    parsed = urlsplit(str(url or ""))
    hostname = parsed.hostname
    if not hostname:
        raise ValueError("请求地址必须包含主机名")
    try:
        results = socket.getaddrinfo(hostname, None)
    except Exception as exc:
        raise ValueError(f"无法解析主机名 {hostname!r}: {exc}") from exc
    for _family, _type, _proto, _canonname, sockaddr in results:
        raw_ip = sockaddr[0]
        try:
            addr = ipaddress.ip_address(raw_ip)
        except ValueError:
            raise ValueError(f"无效 IP 地址: {raw_ip}")
        if not addr.is_global:
            raise ValueError(
                f"拒绝访问非全局可路由地址 {raw_ip}（hostname={hostname!r}），"
                f"可能是内网/环回/链路本地地址，存在 SSRF 风险。"
            )


def request_public_url(method, url, **kwargs):
    _assert_public_host(url)
    parsed = urlsplit(str(url or ""))
    hostname = parsed.hostname
    if not hostname:
        raise ValueError("请求地址必须包含主机名")
    timeout = max(1.0, min(float(kwargs.pop('timeout', 30)), 300.0))
    with SafeHttpClient(
        source_key="ai-workflow",
        allowed_hostnames=(hostname,),
        require_https=False,
        minimum_interval_seconds=0,
        connect_timeout=min(timeout, 10.0),
        read_timeout=timeout,
        total_timeout=timeout,
    ) as client:
        return client.request(method, url, classify_status=False, **kwargs)
