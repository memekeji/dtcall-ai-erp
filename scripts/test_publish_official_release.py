import json
import hashlib
import argparse
import io
import getpass
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from scripts import publish_official_release
from scripts.publish_official_release import publish_release


class OfficialReleasePublisherTests(unittest.TestCase):
    def test_official_upload_does_not_require_deployment_signing_key(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(publish_official_release, '_api_request') as api, \
                patch.object(publish_official_release, '_upload_package') as upload:
            package = Path(temporary) / 'release.zip'
            notes = Path(temporary) / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            package.write_bytes(b'zipdata')
            upload.return_value = {'checksum': hashlib.sha256(b'zipdata').hexdigest(), 'url': '/test.zip'}
            api.return_value = {'id': 42, 'version': '2.0.0'}
            publish_release(package, notes, '2.0.0', 'build', authorization_code='private-publish-code')
            self.assertFalse(any('public-key' in str(call.args) for call in api.call_args_list))
            upload.assert_called_once()

    def setUp(self):
        self.calls = []
        self.host_header_counts = []
        self.releases = [{'id': 7, 'version': '1.0.0', 'title': 'Existing release'}]
        self.upload_checksum = hashlib.sha256(b'zipdata').hexdigest()
        self.redirect_upload = False
        self.publish_status = 200
        calls = self.calls
        host_header_counts = self.host_header_counts

        class Handler(BaseHTTPRequestHandler):
            def do_POST(handler):
                host_header_counts.append(len(handler.headers.get_all('Host') or []))
                body = handler.rfile.read(int(handler.headers.get('Content-Length', 0)))
                calls.append((handler.command, handler.path, handler.headers.get('Authorization', ''), body))
                if handler.headers.get('Authorization') != 'Bearer private-publish-code':
                    self.respond(handler, 401, {'message': 'invalid authorization code'})
                    return
                if handler.path == '/api/publisher/releases/upload':
                    if self.redirect_upload:
                        handler.send_response(302)
                        handler.send_header('Location', '/unexpected-redirect')
                        handler.end_headers()
                        return
                    self.respond(handler, 200, {'data': {
                        'packageUrl': 'https://www.dtcall.cn/downloads/releases/dtcall-2.0.0.zip',
                        'packageName': 'dtcall-2.0.0.zip',
                        'checksum': self.upload_checksum,
                        'checksumType': 'sha256',
                        'packageSize': 7,
                        'manifestUrl': 'https://www.dtcall.cn/api/public/updates/latest',
                    }})
                elif handler.path == '/api/publisher/releases':
                    if self.publish_status != 200:
                        self.respond(handler, self.publish_status, {'message': 'publish rejected'})
                        return
                    release = json.loads(body)
                    release['id'] = len(self.releases) + 1
                    self.releases.append(release)
                    self.respond(handler, 200, {'data': release})
                else:
                    self.respond(handler, 404, {'message': 'not found'})

            def log_message(self, *_):
                pass

        self.handler = Handler
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    @staticmethod
    def respond(handler, status, payload):
        body = json.dumps({'code': status, **payload}).encode()
        handler.send_response(status)
        handler.send_header('Content-Type', 'application/json')
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_uploads_package_and_appends_published_release_without_replacing_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'dtcall-release-2.0.0-linux-x86_64.zip'
            package.write_bytes(b'zipdata')
            notes = root / 'notes.md'
            notes.write_text('# DTCall 2.0.0\n\n- Add customer follow-up reminders\n', encoding='utf-8')
            base_url = f'http://127.0.0.1:{self.server.server_port}'
            result = publish_release(package, notes, '2.0.0', '20261127.123', base_url, authorization_code='private-publish-code')

        self.assertEqual([call[1] for call in self.calls], [
            '/api/publisher/releases/upload',
            '/api/publisher/releases',
        ])
        self.assertIn(b'zipdata', self.calls[0][3])
        self.assertIn(b'name="version"', self.calls[0][3])
        self.assertIn(b'2.0.0', self.calls[0][3])
        self.assertEqual(self.calls[0][2], 'Bearer private-publish-code')
        self.assertEqual(self.calls[1][2], 'Bearer private-publish-code')
        self.assertNotIn('private-publish-code', result)
        self.assertEqual([item['version'] for item in self.releases], ['1.0.0', '2.0.0'])
        release = self.releases[-1]
        self.assertEqual(release['checksum'], hashlib.sha256(b'zipdata').hexdigest())
        self.assertEqual(release['releaseNotesMarkdown'], '# DTCall 2.0.0\n\n- Add customer follow-up reminders')
        self.assertEqual(release['status'], 'published')
        self.assertEqual(release['build'], '20261127.123')

    def test_streams_large_package_multipart_without_buffering_the_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'large-release.zip'
            package.write_bytes(b'x' * (3 * 1024 * 1024))
            package_size = package.stat().st_size
            self.upload_checksum = hashlib.sha256(package.read_bytes()).hexdigest()
            upload = publish_official_release._upload_package(
                f'http://127.0.0.1:{self.server.server_port}', package,
                '2.0.0', 'stable', 'linux-docker-x64', 'private-publish-code')

        self.assertEqual(upload['checksum'], self.upload_checksum)
        body = self.calls[0][3]
        self.assertEqual(self.host_header_counts, [1])
        self.assertIn(b'name="version"', body)
        self.assertIn(b'name="package"; filename="large-release.zip"', body)
        self.assertIn(b'x' * package_size, body)
        self.assertRegex(body[-80:].decode(), r'\r\n------DTCallRelease[0-9a-f]{32}--\r\n$')

    def test_invalid_publisher_code_stops_before_upload(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'release.zip'
            package.write_bytes(b'zipdata')
            notes = root / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, '401') as error:
                publish_release(package, notes, '2.0.0', 'build-2', f'http://127.0.0.1:{self.server.server_port}', authorization_code='invalid-code')

        self.assertEqual([call[1] for call in self.calls], ['/api/publisher/releases/upload'])
        self.assertNotIn('invalid-code', str(error.exception))

    def test_checksum_mismatch_stops_before_saving_a_release(self):
        self.upload_checksum = '0' * 64
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'release.zip'
            package.write_bytes(b'zipdata')
            notes = root / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, 'SHA-256'):
                publish_release(package, notes, '2.0.0', 'build-2', f'http://127.0.0.1:{self.server.server_port}', authorization_code='private-publish-code')

        self.assertEqual([call[1] for call in self.calls], [
            '/api/publisher/releases/upload',
        ])
        self.assertEqual([item['version'] for item in self.releases], ['1.0.0'])

    def test_refuses_untrusted_site_and_malformed_version_before_authentication(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'release.zip'
            package.write_bytes(b'zipdata')
            notes = root / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'API 地址'):
                publish_release(package, notes, '2.0.0', 'build-2', 'https://attacker.example', authorization_code='private-publish-code')
            with self.assertRaisesRegex(ValueError, '版本号'):
                publish_release(package, notes, '../2.0.0', 'build-2', f'http://127.0.0.1:{self.server.server_port}', authorization_code='private-publish-code')

        self.assertEqual(self.calls, [])

    def test_main_prompts_for_code_without_echoing_it(self):
        args = argparse.Namespace(
            package=Path('package.zip'), release_notes=Path('notes.md'), release_public_key_file=Path('release-public.key'), version='2.0.0', build='build-2',
            api_base_url='https://www.dtcall.cn', summary='', channel='stable', platform='linux-docker-x64'
        )
        output = io.StringIO()
        with patch.object(publish_official_release, 'parse_args', return_value=args), \
             patch.object(publish_official_release, 'verify_publish_package'), \
             patch.object(publish_official_release.getpass, 'getpass', return_value='sensitive-code') as prompt, \
             patch.object(publish_official_release, 'publish_release', return_value={'version': '2.0.0', 'url': 'https://www.dtcall.cn/updates', 'checksum': 'a' * 64}) as publish, \
             redirect_stdout(output):
            self.assertEqual(publish_official_release.main(), 0)

        prompt.assert_called_once()
        self.assertEqual(publish.call_args.args[0:4], (args.package, args.release_notes, args.version, args.build))
        self.assertEqual(publish.call_args.kwargs['authorization_code'], 'sensitive-code')
        self.assertNotIn('sensitive-code', output.getvalue())

    def test_no_hidden_input_support_aborts_without_publishing(self):
        with patch.object(publish_official_release, 'parse_args'), \
             patch.object(publish_official_release, 'verify_publish_package'), \
             patch.object(publish_official_release.getpass, 'getpass', side_effect=getpass.GetPassWarning()), \
             patch.object(publish_official_release, 'publish_release') as publish, \
             redirect_stderr(io.StringIO()):
            self.assertEqual(publish_official_release.main(), 1)
        publish.assert_not_called()

    def test_invalid_package_is_rejected_before_requesting_authorization_code(self):
        with patch.object(publish_official_release, 'parse_args'), \
             patch.object(publish_official_release, 'verify_publish_package', side_effect=ValueError('invalid signature')), \
             patch.object(publish_official_release.getpass, 'getpass') as prompt, \
             patch.object(publish_official_release, 'publish_release') as publish, \
             redirect_stderr(io.StringIO()):
            self.assertEqual(publish_official_release.main(), 1)
        prompt.assert_not_called()
        publish.assert_not_called()

    def test_missing_code_never_falls_back_to_admin_credentials(self):
        with patch.dict('os.environ', {'DTCALL_SITE_ADMIN_USERNAME': 'unused-admin', 'DTCALL_SITE_ADMIN_PASSWORD': 'unused-password'}):
            with self.assertRaisesRegex(ValueError, '授权码不能为空'):
                publish_release(Path('missing.zip'), Path('notes.md'), '2.0.0', 'build-2')
        self.assertEqual(self.calls, [])

    def test_redirect_does_not_forward_authorization_code(self):
        self.redirect_upload = True
        with tempfile.TemporaryDirectory() as temporary:
            package = Path(temporary) / 'release.zip'
            package.write_bytes(b'zipdata')
            notes = Path(temporary) / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, '302'):
                publish_release(package, notes, '2.0.0', 'build-2', f'http://127.0.0.1:{self.server.server_port}', authorization_code='private-publish-code')
        self.assertEqual([call[1] for call in self.calls], ['/api/publisher/releases/upload'])

    def test_duplicate_or_failed_save_is_reported_as_failure(self):
        self.publish_status = 409
        with tempfile.TemporaryDirectory() as temporary:
            package = Path(temporary) / 'release.zip'
            package.write_bytes(b'zipdata')
            notes = Path(temporary) / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, '409'):
                publish_release(package, notes, '2.0.0', 'build-2', f'http://127.0.0.1:{self.server.server_port}', authorization_code='private-publish-code')
        self.assertEqual(len(self.releases), 1)
