import argparse
import base64
import binascii
import hmac
import os
from pathlib import Path
from socketserver import ThreadingMixIn
import sys
from wsgiref.simple_server import (
    WSGIRequestHandler, WSGIServer, make_server as _wsgi_make_server,
)

PAGE = Path(__file__).with_name('index.html')
DEFAULT_HOST = '127.0.0.1'
IDLE_TIMEOUT = 1.0


def application(environ, start_response):
    def respond(status, body, *headers):
        names = {name.lower() for name, _ in headers}
        base = [
            ('Cache-Control', 'no-store'),
            ('X-Content-Type-Options', 'nosniff'),
            ('Referrer-Policy', 'no-referrer'),
            ('X-Frame-Options', 'DENY'),
            ('Content-Length', str(len(body))),
        ]
        if 'content-type' not in names:
            base.append(('Content-Type', 'text/plain; charset=utf-8'))
        start_response(status, [*base, *headers])
        return [b'' if environ.get('REQUEST_METHOD') == 'HEAD' else body]

    path = environ.get('PATH_INFO')
    if not isinstance(path, str):
        path = ''
    if path == '/healthz':
        try:
            page_ready = PAGE.is_file()
        except OSError:
            page_ready = False
        ready = bool(os.getenv('TIMELINE_USER')) and len(os.getenv('TIMELINE_PASSWORD', '')) >= 24 and page_ready
        return respond('200 OK' if ready else '503 Service Unavailable', b'OK' if ready else b'Not ready')
    user = os.getenv('TIMELINE_USER', '')
    password = os.getenv('TIMELINE_PASSWORD', '')
    if not user or ':' in user or len(password) < 24:
        return respond('503 Service Unavailable', b'Access is not configured')
    try:
        expected = f'{user}:{password}'.encode('utf-8')
    except UnicodeEncodeError:
        return respond('503 Service Unavailable', b'Access is not configured')
    auth = environ.get('HTTP_AUTHORIZATION', '')
    if not isinstance(auth, str):
        auth = ''
    scheme, _, token = auth.partition(' ')
    supplied = b''
    if scheme.lower() == 'basic' and len(token) <= 4096:
        try:
            supplied = base64.b64decode(token, validate=True)
        except (ValueError, binascii.Error):
            pass
    if not hmac.compare_digest(supplied, expected):
        return respond('401 Unauthorized', b'Authentication required', ('WWW-Authenticate', 'Basic realm="Apollyon Timeline", charset="UTF-8"'))
    if path not in ('/', '/index.html'):
        return respond('404 Not Found', b'Not found')
    if environ.get('REQUEST_METHOD') not in ('GET', 'HEAD'):
        return respond('405 Method Not Allowed', b'Method not allowed', ('Allow', 'GET, HEAD'))
    try:
        page = PAGE.read_bytes()
    except Exception:
        return respond('503 Service Unavailable', b'Page unavailable')
    return respond('200 OK', page, ('Content-Type', 'text/html; charset=utf-8'))


class TimelineRequestHandler(WSGIRequestHandler):
    timeout = IDLE_TIMEOUT

    def log_message(self, format, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except (TimeoutError, ConnectionError, OSError):
            pass
        except Exception:
            try:
                self.send_error(500, 'Server error')
            except Exception:
                pass

    def parse_request(self):
        if not super().parse_request():
            return False
        words = self.requestline.split()
        if len(words) >= 2 and words[1].startswith('//'):
            self.send_error(400, 'Bad request target')
            return False
        return True

    def send_error(self, code, message=None, explain=None):
        if code == 414:
            code, message = 400, 'Bad request'
        bodies = {
            400: b'Bad request\n',
            431: b'Request headers too large\n',
            505: b'HTTP version not supported\n',
        }
        body = bodies.get(code, b'Request error\n')
        try:
            self.request_version = 'HTTP/1.0'
            self.send_response(code, message)
            self.send_header('Connection', 'close')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if getattr(self, 'command', None) != 'HEAD':
                self.wfile.write(body)
        except Exception:
            pass


class TimelineWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    allow_reuse_address = True
    block_on_close = False

    def handle_error(self, request, client_address):
        pass


def make_server(host=DEFAULT_HOST, port=0, app=None):
    if app is None:
        app = application
    return _wsgi_make_server(
        host, int(port), app,
        server_class=TimelineWSGIServer, handler_class=TimelineRequestHandler,
    )


def _port(value):
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError('port must be an integer')
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError('port must be between 0 and 65535')
    return port


def _default_port():
    raw = os.getenv('PORT', '8000')
    try:
        port = int(raw)
    except (TypeError, ValueError):
        return 8000
    return port if 0 <= port <= 65535 else 8000


def main(argv=None):
    parser = argparse.ArgumentParser(description='Apollyon Timeline local web server')
    parser.add_argument(
        '--host', default=DEFAULT_HOST,
        help='Bind address (default: 127.0.0.1; use 0.0.0.0 only when explicitly needed)',
    )
    parser.add_argument('--port', type=_port, default=_default_port(), help='Bind port (default: PORT or 8000)')
    args = parser.parse_args(argv)
    try:
        httpd = make_server(args.host, args.port)
    except OSError as exc:
        print(f'could not bind {args.host}:{args.port}: {exc.strerror or "error"}', file=sys.stderr)
        return 1
    with httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
