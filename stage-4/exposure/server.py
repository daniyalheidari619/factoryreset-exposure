"""HTTP plumbing: a threaded server that hands each request to `Service.handle`."""

import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 256 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    """One connection; keep-alive, one buffered write per response."""

    protocol_version = "HTTP/1.1"
    wbufsize = 1 << 16
    service = None

    def setup(self):
        super().setup()
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def _serve(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.close_connection = True
            self._send(422, b'{"error":{"code":"validation_failed","message":"bad Content-Length"}}')
            return
        raw = self.rfile.read(length) if length else b""
        status, body = self.service.handle(self.command, self.path, self.headers, raw)
        self._send(status, body)

    def _send(self, status, body):
        self.send_response(status)
        if body is None:
            self.send_header("Content-Length", "0")
        else:
            content_type = "application/json"
            if self.command == "GET" and self.path.partition("?")[0] == "/dashboard":
                content_type = "text/html; charset=utf-8"
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(
                sum(map(len, body)) if isinstance(body, list) else len(body)))
        self.end_headers()
        for piece in body if isinstance(body, list) else (body,):
            if piece is not None:
                self.wfile.write(piece)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _serve

    def log_message(self, *_):
        """Requests are not logged."""


class Server(ThreadingHTTPServer):
    """Many connections at once, with room to queue them."""

    daemon_threads = True
    request_queue_size = 256


def make_server(port, service):
    """A server on `port` answering with `service`."""
    handler = type("BoundHandler", (Handler,), {"service": service})
    return Server(("0.0.0.0", port), handler)
