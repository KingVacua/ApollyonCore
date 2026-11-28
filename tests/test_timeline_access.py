import base64
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('timeline_server', Path(__file__).resolve().parents[1] / 'timeline' / 'server.py')
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class TimelineAccessTest(unittest.TestCase):
    def request(self, path='/', auth='', method='GET'):
        response = {}
        def start(status, headers):
            response.update(status=status, headers=dict(headers))
        response['body'] = b''.join(server.application({'PATH_INFO': path, 'HTTP_AUTHORIZATION': auth, 'REQUEST_METHOD': method}, start))
        return response

    def test_fail_closed_without_configuration(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(self.request()['status'], '503 Service Unavailable')
            self.assertEqual(self.request('/healthz')['status'], '503 Service Unavailable')

    def test_denies_missing_malformed_and_wrong_credentials(self):
        with patch.dict('os.environ', {'TIMELINE_USER': 'test', 'TIMELINE_PASSWORD': 'x' * 24}, clear=True):
            for auth in ('', 'Basic !', 'Basic dGVzdDp3cm9uZw=='):
                result = self.request(auth=auth)
                self.assertEqual(result['status'], '401 Unauthorized')
                self.assertIn('WWW-Authenticate', result['headers'])
                self.assertNotIn(b'<html', result['body'])

    def test_valid_auth_only_serves_app_and_health_reveals_no_app(self):
        with patch.dict('os.environ', {'TIMELINE_USER': 'test', 'TIMELINE_PASSWORD': 'x' * 24}, clear=True):
            auth = 'Basic ' + base64.b64encode(('test:' + 'x' * 24).encode()).decode()
            result = self.request(auth=auth)
            self.assertEqual(result['status'], '200 OK')
            self.assertEqual(result['headers']['Cache-Control'], 'no-store')
            self.assertIn(b'Apollyon Timeline', result['body'])
            self.assertEqual(self.request('/server.py', auth)['status'], '404 Not Found')
            self.assertEqual(self.request(auth=auth, method='HEAD')['body'], b'')
            self.assertEqual(self.request('/healthz')['body'], b'OK')
