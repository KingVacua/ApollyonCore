import base64
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'timeline_server', Path(__file__).resolve().parents[1] / 'timeline' / 'server.py'
)
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

USER = 'test-user'
PASSWORD = 'x' * 24
AUTH = 'Basic ' + base64.b64encode(f'{USER}:{PASSWORD}'.encode()).decode()


class TimelineHardeningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)
        self.addCleanup(self._stop_server)
        self.env = patch.dict(
            os.environ, {'TIMELINE_USER': USER, 'TIMELINE_PASSWORD': PASSWORD}, clear=True
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.httpd = server.make_server('127.0.0.1', 0)
        self.worker = Thread(target=self.httpd.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        self.worker.start()
        self.host, self.port = self.httpd.server_address[:2]

    def _stop_server(self):
        if getattr(self, 'httpd', None) is not None:
            self.httpd.shutdown()
            self.worker.join(timeout=3)
            self.httpd.server_close()

    def exchange(self, raw, timeout=4.0, address=None):
        if isinstance(raw, str):
            raw = raw.encode('latin-1')
        data = b''
        target = address or (self.host, self.port)
        with socket.create_connection(target, timeout=timeout) as sock:
            sock.settimeout(timeout)
            if raw:
                sock.sendall(raw)
            while True:
                try:
                    chunk = sock.recv(65536)
                except (ConnectionResetError, BrokenPipeError):
                    break
                if not chunk:
                    break
                data += chunk
        return data

    def request(self, target='/', method='GET', auth=True, version='HTTP/1.0', extra=b'', body=b''):
        target_bytes = target if isinstance(target, bytes) else target.encode('latin-1')
        headers = b'Host: 127.0.0.1\r\n'
        if auth:
            headers += f'Authorization: {AUTH}\r\n'.encode()
        if body:
            headers += f'Content-Length: {len(body)}\r\n'.encode()
        headers += extra
        raw = method.encode() + b' ' + target_bytes + b' ' + version.encode() + b'\r\n'
        return self.exchange(raw + headers + b'\r\n' + body)

    def status(self, response):
        return int(response.split(b'\r\n', 1)[0].split()[1])

    def assert_plain(self, response, statuses):
        self.assertIn(self.status(response), statuses, response[:200])
        self.assertNotIn(b'<html', response.lower())
        self.assertNotIn(b'Traceback', response)

    def assert_normal_request(self):
        response = self.request('/')
        self.assertEqual(self.status(response), 200, response[:200])
        self.assertIn(b'Apollyon Timeline', response)

    def test_default_bind_is_loopback(self):
        self.assertEqual(server.DEFAULT_HOST, '127.0.0.1')
        with server.make_server() as httpd:
            self.assertEqual(httpd.server_address[0], '127.0.0.1')

    def test_cli_defaults_to_loopback_and_serves_healthz(self):
        probe = socket.socket()
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        script = Path(__file__).resolve().parents[1] / 'timeline' / 'server.py'
        process = subprocess.Popen(
            [sys.executable, str(script), '--port', str(port)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            response = b''
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                try:
                    response = self.exchange(
                        b'GET /healthz HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n',
                        address=('127.0.0.1', port),
                    )
                except OSError:
                    time.sleep(0.05)
                    continue
                break
            self.assertTrue(response.startswith(b'HTTP/1.0 200'))
        finally:
            process.terminate()
            out, err = process.communicate(timeout=3)
        self.assertNotIn('Traceback', out + err)

    def test_path_traversal_and_unusual_paths_are_plain_404_or_400(self):
        outside = self.tmp_path / 'outside-secret.txt'
        outside.write_bytes(b'OUTSIDE_SECRET_BYTES')
        served = self.tmp_path / 'served'
        served.mkdir()
        (served / 'index.html').write_text('served')
        (served / '.env').write_text('DOTFILE_SECRET')
        os.symlink(outside, served / 'link-out')
        paths = [
            b'/../', b'/..%2f', b'/%2e%2e/', b'/..\\', b'/a//b', b'//',
            b'///', b'//index.html', b'/etc/passwd', b'/%00', b'/\x00',
            b'http://example.test/../etc/passwd', b'/missing.html',
            b'/served/', b'/.env', b'/link-out', b'/' + b'a' * 20000,
        ]
        for path in paths:
            with self.subTest(path=path[:40]):
                response = self.request(path)
                self.assert_plain(response, {400, 404})
                self.assertNotIn(b'OUTSIDE_SECRET_BYTES', response)
                self.assertNotIn(b'DOTFILE_SECRET', response)
        self.assert_normal_request()

    def test_very_long_path_and_very_long_query_are_plain_errors(self):
        response = self.request(b'/' + b'a' * 70000)
        self.assert_plain(response, {400, 404})
        self.assert_normal_request()
        response = self.request('/?x=' + 'a' * 5000)
        self.assertEqual(self.status(response), 200)
        self.assertIn(b'Apollyon Timeline', response)
        response = self.request('/?x=' + 'a' * 70000)
        self.assert_plain(response, {400})
        self.assert_normal_request()

    def test_unknown_method_bad_version_and_no_headers(self):
        cases = [
            self.request('/', method='POST'),
            self.request('/', method='TRACE'),
            self.request('/', version='HTTP/9.9'),
            self.exchange(b'GET / HTTP/1.0\r\n\r\n'),
        ]
        for response in cases:
            self.assertNotIn(b'Traceback', response)
            self.assertRegex(response.split(b'\r\n', 1)[0], rb'HTTP/1\.[01] \d{3}')
            self.assertNotIn(b'<html', response.lower())
        self.assert_normal_request()

    def test_empty_garbage_and_huge_header_requests_do_not_crash(self):
        garbage = self.exchange(b'\xff\xfe\x00garbage\r\n\r\n')
        self.assert_plain(garbage, {400})
        huge = self.request('/', extra=b'X-Huge: ' + b'a' * 70000 + b'\r\n')
        self.assert_plain(huge, {400, 431})
        for raw in (b'', b'\r\n\r\n'):
            with socket.create_connection((self.host, self.port), timeout=2) as sock:
                if raw:
                    sock.sendall(raw)
                sock.shutdown(socket.SHUT_WR)
                sock.recv(1024)
        self.assert_normal_request()

    def test_oversized_body_on_wrong_method_does_not_hang(self):
        body = b'x' * 100000
        response = self.request('/', method='POST', body=body)
        self.assert_plain(response, {405})
        self.assert_normal_request()

    def test_idle_client_times_out_without_blocking_normal_request(self):
        idle = socket.create_connection((self.host, self.port), timeout=2)
        try:
            start = time.monotonic()
            self.assert_normal_request()
            idle.settimeout(3.5)
            closed = idle.recv(1024)
            elapsed = time.monotonic() - start
        finally:
            idle.close()
        self.assertEqual(closed, b'')
        self.assertLess(elapsed, 3.0)
        self.assert_normal_request()

    def test_query_values_are_ignored_or_plain_404(self):
        for target in ('/?id=abc', '/?id=1&id=2', '/?id=', '/?', '/?id=1&extra=2'):
            response = self.request(target)
            self.assertEqual(self.status(response), 200, target)
            self.assertIn(b'Apollyon Timeline', response)
        for target in ('/event/abc', '/event?id=abc', '/range?start=bad', '/timeline.json'):
            response = self.request(target)
            self.assert_plain(response, {404})
        self.assert_normal_request()

    def test_bad_request_does_not_print_traceback_to_stderr(self):
        captured = io.StringIO()
        with contextlib.redirect_stderr(captured):
            self.request('/')
            self.request('/../')
            self.request(b'/' + b'a' * 70000)
            self.request('/', version='HTTP/9.9')
            self.assertEqual(self.status(self.request('/missing')), 404)
        self.assertNotIn('Traceback', captured.getvalue())
        self.assert_normal_request()

    def test_malformed_timeline_data_files_are_never_read_or_leaked(self):
        files = {
            'malformed.json': b'{"broken": ',
            'invalid-utf8.json': b'\xff\xfe\x00BAD_TIMELINE_CONTENT',
            'deep.json': b'[' * 2000 + b'0' + b']' * 2000,
            'huge.json': b'{"value":"' + b'HUGE_TIMELINE_CONTENT' * 50000 + b'"}',
            'empty.json': b'',
        }
        for name, data in files.items():
            (self.tmp_path / name).write_bytes(data)
        for name in files:
            for target in (f'/timeline.json', f'/data/{name}', f'/{name}'):
                response = self.request(target)
                self.assert_plain(response, {404})
                self.assertNotIn(b'HUGE_TIMELINE_CONTENT', response)
                self.assertNotIn(b'BAD_TIMELINE_CONTENT', response)
        self.assert_normal_request()

    def test_page_source_uses_safe_text_sinks(self):
        html = (Path(__file__).resolve().parents[1] / 'timeline' / 'index.html').read_text()
        for sink in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'eval(', 'new Function'):
            self.assertNotIn(sink, html)
        self.assertIn("$('stats').textContent", html)
        self.assertIn("$('status').textContent", html)
        self.assertIn('li.textContent', html)
        self.assertIn('Saved history could not be read', html)
        self.assertIn('Import failed; existing records were not changed.', html)

    def test_unavailable_page_is_plain_error_not_traceback(self):
        with patch.object(server, 'PAGE', self.tmp_path / 'missing.html'):
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                response = self.request('/')
            self.assert_plain(response, {503})
            self.assertNotIn('Traceback', captured.getvalue())
        self.assert_normal_request()

    def test_files_and_read_only_served_files_are_unchanged(self):
        served = self.tmp_path / 'served'
        served.mkdir()
        page_copy = served / 'index.html'
        page_copy.write_bytes(b'READ_ONLY_PAGE')
        page_copy.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        secret = self.tmp_path / 'secret.txt'
        secret.write_bytes(b'SECRET_UNCHANGED')
        page = Path(__file__).resolve().parents[1] / 'timeline' / 'index.html'
        before_page = page.read_bytes()
        before_mode = page.stat().st_mode
        before_files = {
            p.relative_to(self.tmp_path): (p.read_bytes(), p.stat().st_mode)
            for p in self.tmp_path.rglob('*') if p.is_file()
        }
        old_cwd = os.getcwd()
        os.chdir(self.tmp_path)
        try:
            self.assert_plain(self.request('/../secret.txt'), {400, 404})
        finally:
            os.chdir(old_cwd)
        self.assertEqual(page.read_bytes(), before_page)
        self.assertEqual(page.stat().st_mode, before_mode)
        after_files = {
            p.relative_to(self.tmp_path): (p.read_bytes(), p.stat().st_mode)
            for p in self.tmp_path.rglob('*') if p.is_file()
        }
        self.assertEqual(after_files, before_files)
        self.assertEqual(page_copy.read_bytes(), b'READ_ONLY_PAGE')
        self.assertEqual(secret.read_bytes(), b'SECRET_UNCHANGED')


if __name__ == '__main__':
    unittest.main()
