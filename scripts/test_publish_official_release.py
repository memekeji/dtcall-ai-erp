import json
import hashlib
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from scripts.publish_official_release import publish_release


class OfficialReleasePublisherTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.releases = [{'id': 7, 'version': '1.0.0', 'title': 'Existing release'}]
        self.login_status = 200
        self.upload_checksum = hashlib.sha256(b'zipdata').hexdigest()
        calls = self.calls

        class Handler(BaseHTTPRequestHandler):
            def do_POST(handler):
                body = handler.rfile.read(int(handler.headers.get('Content-Length', 0)))
                calls.append((handler.command, handler.path, handler.headers.get('Authorization', ''), body))
                if handler.path == '/api/admin/auth/login':
                    self.respond(handler, self.login_status, {'data': {'token': 'private-session-token'}})
                elif handler.path == '/api/admin/releases/upload':
                    self.respond(handler, 200, {'data': {
                        'packageUrl': 'https://www.dtcall.cn/downloads/releases/dtcall-2.0.0.zip',
                        'packageName': 'dtcall-2.0.0.zip',
                        'checksum': self.upload_checksum,
                        'checksumType': 'sha256',
                        'packageSize': 7,
                        'manifestUrl': 'https://www.dtcall.cn/api/public/updates/latest',
                    }})
                else:
                    self.respond(handler, 404, {'message': 'not found'})

            def do_GET(handler):
                calls.append((handler.command, handler.path, handler.headers.get('Authorization', ''), b''))
                self.respond(handler, 200, {'data': self.releases})

            def do_PUT(handler):
                body = handler.rfile.read(int(handler.headers.get('Content-Length', 0)))
                calls.append((handler.command, handler.path, handler.headers.get('Authorization', ''), body))
                self.releases = json.loads(body)
                self.respond(handler, 200, {'data': self.releases})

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
            with patch.dict('os.environ', {
                'DTCALL_SITE_ADMIN_USERNAME': 'publisher',
                'DTCALL_SITE_ADMIN_PASSWORD': 'secret-for-test',
            }):
                result = publish_release(package, notes, '2.0.0', '20261127.123', base_url)

        self.assertEqual([call[1] for call in self.calls], [
            '/api/admin/auth/login',
            '/api/admin/releases/upload',
            '/api/admin/releases',
            '/api/admin/releases',
        ])
        self.assertIn(b'zipdata', self.calls[1][3])
        self.assertIn(b'name="version"', self.calls[1][3])
        self.assertIn(b'2.0.0', self.calls[1][3])
        self.assertEqual(self.calls[1][2], 'Bearer private-session-token')
        self.assertEqual(self.calls[2][2], 'Bearer private-session-token')
        self.assertEqual(self.calls[3][2], 'Bearer private-session-token')
        self.assertNotIn('secret-for-test', result)
        self.assertEqual([item['version'] for item in self.releases], ['1.0.0', '2.0.0'])
        release = self.releases[-1]
        self.assertEqual(release['checksum'], hashlib.sha256(b'zipdata').hexdigest())
        self.assertEqual(release['releaseNotesMarkdown'], '# DTCall 2.0.0\n\n- Add customer follow-up reminders')
        self.assertEqual(release['status'], 'published')
        self.assertEqual(release['build'], '20261127.123')

    def test_login_failure_stops_before_upload_and_does_not_expose_secrets(self):
        self.login_status = 401
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'release.zip'
            package.write_bytes(b'zipdata')
            notes = root / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            with patch.dict('os.environ', {
                'DTCALL_SITE_ADMIN_USERNAME': 'publisher',
                'DTCALL_SITE_ADMIN_PASSWORD': 'secret-for-test',
            }):
                with self.assertRaisesRegex(RuntimeError, '401') as error:
                    publish_release(package, notes, '2.0.0', 'build-2', f'http://127.0.0.1:{self.server.server_port}')

        self.assertEqual([call[1] for call in self.calls], ['/api/admin/auth/login'])
        self.assertNotIn('secret-for-test', str(error.exception))

    def test_checksum_mismatch_stops_before_saving_a_release(self):
        self.upload_checksum = '0' * 64
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'release.zip'
            package.write_bytes(b'zipdata')
            notes = root / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            with patch.dict('os.environ', {
                'DTCALL_SITE_ADMIN_USERNAME': 'publisher',
                'DTCALL_SITE_ADMIN_PASSWORD': 'secret-for-test',
            }):
                with self.assertRaisesRegex(RuntimeError, 'SHA-256'):
                    publish_release(package, notes, '2.0.0', 'build-2', f'http://127.0.0.1:{self.server.server_port}')

        self.assertEqual([call[1] for call in self.calls], [
            '/api/admin/auth/login',
            '/api/admin/releases/upload',
        ])
        self.assertEqual([item['version'] for item in self.releases], ['1.0.0'])

    def test_refuses_untrusted_site_and_malformed_version_before_authentication(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'release.zip'
            package.write_bytes(b'zipdata')
            notes = root / 'notes.md'
            notes.write_text('- Change\n', encoding='utf-8')
            with patch.dict('os.environ', {
                'DTCALL_SITE_ADMIN_USERNAME': 'publisher',
                'DTCALL_SITE_ADMIN_PASSWORD': 'secret-for-test',
            }):
                with self.assertRaisesRegex(ValueError, 'API 地址'):
                    publish_release(package, notes, '2.0.0', 'build-2', 'https://attacker.example')
                with self.assertRaisesRegex(ValueError, '版本号'):
                    publish_release(package, notes, '../2.0.0', 'build-2', f'http://127.0.0.1:{self.server.server_port}')

        self.assertEqual(self.calls, [])
