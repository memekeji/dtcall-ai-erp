#!/usr/bin/env python3
"""Publish one verified DTCall update package through the official site API."""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_API_BASE_URL = 'https://www.dtcall.cn'


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api-base-url', default=DEFAULT_API_BASE_URL)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--release-notes', type=Path, required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--build', required=True)
    parser.add_argument('--summary', default='')
    parser.add_argument('--channel', default='stable')
    parser.add_argument('--platform', default='linux-docker-x64')
    return parser.parse_args()


def _api_request(base_url: str, path: str, method: str, token: str = '', data: bytes | None = None, content_type: str = 'application/json') -> object:
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    if data is not None:
        headers['Content-Type'] = content_type
    request = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'官网接口 {path} 返回 HTTP {error.code}') from None
    except urllib.error.URLError as error:
        raise RuntimeError(f'官网接口 {path} 请求失败：{error.reason}') from None
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise RuntimeError(f'官网接口 {path} 返回了无效 JSON') from error
    if not isinstance(payload, dict) or payload.get('code') != 200:
        message = payload.get('message', '请求失败') if isinstance(payload, dict) else '响应格式错误'
        raise RuntimeError(f'官网接口 {path} 失败：{message}')
    return payload.get('data')


def _upload_package(base_url: str, path: Path, version: str, channel: str, platform: str, token: str) -> dict:
    filename = path.name
    if not re.fullmatch(r'[A-Za-z0-9_.-]+\.zip', filename):
        raise ValueError('更新包文件名不合法')
    boundary = '----DTCallRelease' + uuid.uuid4().hex
    parts = []
    fields = {'version': version, 'channel': channel, 'platform': platform}
    for name, value in fields.items():
        parts.extend((
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            value.encode('utf-8'),
            b'\r\n',
        ))
    content_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    parts.extend((
        f'--{boundary}\r\nContent-Disposition: form-data; name="package"; filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'.encode(),
        path.read_bytes(),
        f'\r\n--{boundary}--\r\n'.encode(),
    ))
    result = _api_request(
        base_url,
        '/api/admin/releases/upload',
        'POST',
        token,
        b''.join(parts),
        f'multipart/form-data; boundary={boundary}',
    )
    if not isinstance(result, dict):
        raise RuntimeError('官网更新包接口返回了无效数据')
    return result


def publish_release(package: Path, notes_file: Path, version: str, build: str, api_base_url: str = DEFAULT_API_BASE_URL, summary: str = '', channel: str = 'stable', platform: str = 'linux-docker-x64') -> dict:
    parsed_url = urllib.parse.urlparse(api_base_url)
    allowed_hosts = {'www.dtcall.cn', 'localhost', '127.0.0.1', '::1'}
    if (
        parsed_url.scheme not in ('http', 'https')
        or not parsed_url.netloc
        or parsed_url.path not in ('', '/')
        or parsed_url.query
        or parsed_url.fragment
        or parsed_url.username
        or parsed_url.password
        or (parsed_url.hostname or '').lower() not in allowed_hosts
    ):
        raise ValueError('官网 API 地址格式不正确')
    if parsed_url.scheme != 'https' and parsed_url.hostname not in ('localhost', '127.0.0.1', '::1'):
        raise ValueError('官网 API 必须使用 HTTPS')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,63}', version) or version in {'.', '..'}:
        raise ValueError('版本号格式不正确')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,31}', channel):
        raise ValueError('发布渠道格式不正确')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,31}', platform):
        raise ValueError('目标平台格式不正确')
    base_url = api_base_url.rstrip('/')
    username = os.environ.get('DTCALL_SITE_ADMIN_USERNAME', '')
    password = os.environ.get('DTCALL_SITE_ADMIN_PASSWORD', '')
    if not username or not password:
        raise ValueError('请在环境变量中配置官网发布账号与密码')
    if not package.is_file() or package.stat().st_size == 0:
        raise ValueError('更新包文件不存在或为空')
    if not notes_file.is_file():
        raise ValueError('更新日志文件不存在')
    notes = notes_file.read_text(encoding='utf-8').strip()
    if not notes:
        raise ValueError('更新日志内容不能为空')

    login = _api_request(
        base_url,
        '/api/admin/auth/login',
        'POST',
        data=json.dumps({'username': username, 'password': password}).encode('utf-8'),
    )
    if not isinstance(login, dict) or not login.get('token'):
        raise RuntimeError('官网管理后台登录未返回有效会话')
    token = login['token']

    upload = _upload_package(base_url, package, version, channel, platform, token)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    if upload.get('checksum') != digest:
        raise RuntimeError('官网返回的更新包 SHA-256 与本地文件不一致')
    existing = _api_request(base_url, '/api/admin/releases', 'GET', token)
    if not isinstance(existing, list) or any(not isinstance(item, dict) for item in existing):
        raise RuntimeError('官网现有版本列表格式不正确')
    if any(item.get('version') == version and item.get('channel') == channel and item.get('platform') == platform for item in existing):
        raise RuntimeError(f'官网已经存在版本 {version}，取消重复发布')

    published_at = datetime.now(timezone.utc).isoformat()
    highlights = [line[2:].strip() for line in notes.splitlines() if line.startswith('- ')][:3]
    release_summary = summary.strip() or (highlights[0] if highlights else f'DTCall {version} 稳定版更新')
    release = {
        'version': version,
        'title': f'DTCall {version} 稳定版',
        'summary': release_summary,
        'packageUrl': upload.get('packageUrl', ''),
        'packageName': upload.get('packageName', ''),
        'checksum': digest,
        'checksumType': 'sha256',
        'manifestUrl': upload.get('manifestUrl', ''),
        'target': 'Ubuntu 22.04 x86_64 / Docker Compose',
        'channel': channel,
        'platform': platform,
        'build': build,
        'packageSize': package.stat().st_size,
        'minSupportedVersion': '1.0.0',
        'forceUpdate': False,
        'dockerImageTags': [],
        'releaseNotesMarkdown': notes,
        'status': 'published',
        'publishedAt': published_at,
        'updatedAt': published_at,
        'highlights': highlights,
    }
    saved = _api_request(
        base_url,
        '/api/admin/releases',
        'PUT',
        token,
        json.dumps([*existing, release], ensure_ascii=False).encode('utf-8'),
    )
    if not isinstance(saved, list) or not any(isinstance(item, dict) and item.get('version') == version for item in saved):
        raise RuntimeError('官网未确认保存新版本')
    return {'version': version, 'url': f'{DEFAULT_API_BASE_URL}/updates', 'checksum': digest}


def main() -> int:
    args = parse_args()
    try:
        result = publish_release(args.package, args.release_notes, args.version, args.build, args.api_base_url, args.summary, args.channel, args.platform)
    except (OSError, RuntimeError, ValueError) as error:
        print(f'官网版本发布失败：{error}', file=sys.stderr)
        return 1
    print(f"已发布版本 {result['version']}：{result['url']}")
    print(f"sha256={result['checksum']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
