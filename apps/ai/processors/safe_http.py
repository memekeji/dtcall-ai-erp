"""SSRF-resistant HTTP requests for configured AI workflow nodes."""

from urllib.parse import urlsplit

from apps.spider.connectors.http import SafeHttpClient


def request_public_url(method, url, **kwargs):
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
