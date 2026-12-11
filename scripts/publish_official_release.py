#!/usr/bin/env python3
"""Publish one verified DTCall update package through the official site API."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import mimetypes
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
import warnings
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_API_BASE_URL = 'https://www.dtcall.cn'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api-base-url', default=DEFAULT_API_BASE_URL)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--release-notes', type=Path, required=True)
    parser.add_argument('--release-public-key-file', type=Path, required=True, help='独立核对的发行验签公钥文件')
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
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=60) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        raise RuntimeError(f'官网接口 {path} 返回 HTTP {status}') from None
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
        '/api/publisher/releases/upload',
        'POST',
        token,
        b''.join(parts),
        f'multipart/form-data; boundary={boundary}',
    )
    if not isinstance(result, dict):
        raise RuntimeError('官网更新包接口返回了无效数据')
    return result


def publish_release(package: Path, notes_file: Path, version: str, build: str, api_base_url: str = DEFAULT_API_BASE_URL, summary: str = '', channel: str = 'stable', platform: str = 'linux-docker-x64', authorization_code: str = '') -> dict:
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
    if not authorization_code.strip():
        raise ValueError('官网发布授权码不能为空')
    if not re.fullmatch(r'[A-Za-z0-9_-]{12,128}', authorization_code):
        raise ValueError('官网发布授权码格式不正确')
    if not package.is_file() or package.stat().st_size == 0:
        raise ValueError('更新包文件不存在或为空')
    if not notes_file.is_file():
        raise ValueError('更新日志文件不存在')
    notes = notes_file.read_text(encoding='utf-8').strip()
    if not notes:
        raise ValueError('更新日志内容不能为空')

    upload = _upload_package(base_url, package, version, channel, platform, authorization_code)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    if upload.get('checksum') != digest:
        raise RuntimeError('官网返回的更新包 SHA-256 与本地文件不一致')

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
        'highlights': highlights,
    }
    saved = _api_request(
        base_url,
        '/api/publisher/releases',
        'POST',
        authorization_code,
        json.dumps(release, ensure_ascii=False).encode('utf-8'),
    )
    if not isinstance(saved, dict) or saved.get('version') != version:
        raise RuntimeError('官网未确认保存新版本')
    return {'version': version, 'url': f'{DEFAULT_API_BASE_URL}/updates', 'checksum': digest}


def verify_publish_package(args):
    from scripts.verify_release_package import verify_package
    try:
        signed = verify_package(args.package, args.release_public_key_file.read_text(encoding='ascii').strip(),
                                args.version, args.build, notes=args.release_notes.read_text(encoding='utf-8').strip())
    except Exception as exc:
        raise ValueError('发行包未通过签名及完整性核验: ' + str(exc)) from exc
    return signed


def main() -> int:
    args = parse_args()
    try:
        verify_publish_package(args)
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            authorization_code = getpass.getpass('请输入官网后台生成的发布授权码（输入不显示）: ').strip()
        result = publish_release(args.package, args.release_notes, args.version, args.build, args.api_base_url, args.summary, args.channel, args.platform, authorization_code=authorization_code)
    except (getpass.GetPassWarning, EOFError):
        print('官网版本发布失败：当前终端无法安全读取授权码，请在支持隐藏输入的本地终端运行。', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('\n已取消官网版本发布。', file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError) as error:
        print(f'官网版本发布失败：{error}', file=sys.stderr)
        return 1
    print(f"已发布版本 {result['version']}：{result['url']}")
    print(f"sha256={result['checksum']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
