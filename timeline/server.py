import base64
import binascii
import hmac
import os
from pathlib import Path

PAGE = Path(__file__).with_name('index.html')


def application(environ, start_response):
    def respond(status, body, *headers):
        start_response(status, [('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'), ('X-Frame-Options', 'DENY'), ('Content-Length', str(len(body))), *headers])
        return [b'' if environ.get('REQUEST_METHOD') == 'HEAD' else body]

    path = environ.get('PATH_INFO')
    if path == '/healthz':
        ready = bool(os.getenv('TIMELINE_USER')) and len(os.getenv('TIMELINE_PASSWORD', '')) >= 24 and PAGE.is_file()
        return respond('200 OK' if ready else '503 Service Unavailable', b'OK' if ready else b'Not ready')
    user = os.getenv('TIMELINE_USER', '')
    password = os.getenv('TIMELINE_PASSWORD', '')
    if not user or ':' in user or len(password) < 24:
        return respond('503 Service Unavailable', b'Access is not configured')
    scheme, _, token = environ.get('HTTP_AUTHORIZATION', '').partition(' ')
    supplied = b''
    if scheme.lower() == 'basic' and len(token) <= 4096:
        try:
            supplied = base64.b64decode(token, validate=True)
        except (ValueError, binascii.Error):
            pass
    if not hmac.compare_digest(supplied, f'{user}:{password}'.encode('utf-8')):
        return respond('401 Unauthorized', b'Authentication required', ('WWW-Authenticate', 'Basic realm="Apollyon Timeline", charset="UTF-8"'))
    if path not in ('/', '/index.html'):
        return respond('404 Not Found', b'Not found')
    if environ.get('REQUEST_METHOD') not in ('GET', 'HEAD'):
        return respond('405 Method Not Allowed', b'Method not allowed', ('Allow', 'GET, HEAD'))
    return respond('200 OK', PAGE.read_bytes(), ('Content-Type', 'text/html; charset=utf-8'))
