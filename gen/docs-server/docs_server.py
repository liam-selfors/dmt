"""Docs Server: a static, read-only HTTP server for a generated docs directory."""

import mimetypes
import os
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

_ALLOW = "GET, HEAD"


def _content_type(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".html":
        return "text/html; charset=utf-8"
    if ext == ".json":
        return "application/json"
    guessed = mimetypes.guess_type(path)[0]
    return guessed or "application/octet-stream"


def _make_handler(root):
    class _DocsHandler(BaseHTTPRequestHandler):
        def _resolve(self):
            url_path = unquote(urlsplit(self.path).path)
            if url_path == "/":
                return os.path.join(root, "index.html")
            target = os.path.realpath(os.path.join(root, url_path.lstrip("/")))
            if os.path.commonpath([root, target]) != root:
                return None
            if not os.path.isfile(target):
                return None
            return target

        def _send_empty(self, code, allow):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            if allow:
                self.send_header("Allow", _ALLOW)
            self.end_headers()

        def _serve(self, with_body):
            target = self._resolve()
            if target is None:
                self._send_empty(404, False)
                return
            with open(target, "rb") as fh:
                data = fh.read()
            self.send_response(200)
            self.send_header("Content-Type", _content_type(target))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if with_body:
                self.wfile.write(data)

        def do_GET(self):
            self._serve(True)

        def do_HEAD(self):
            self._serve(False)

        def _method_not_allowed(self):
            self._send_empty(405, True)

        def __getattr__(self, name):
            if name.startswith("do_"):
                return self._method_not_allowed
            raise AttributeError(name)

    return _DocsHandler


def make_server(directory, *, host="127.0.0.1", port=8080):
    root = os.path.realpath(directory)
    index = os.path.join(root, "index.html")
    if not os.path.isfile(index):
        raise FileNotFoundError(index)
    return ThreadingHTTPServer((host, port), _make_handler(root))


def run(directory, *, host="127.0.0.1", port=8080, open_browser=False):
    server = make_server(directory, host=host, port=port)
    try:
        bound_port = server.server_address[1]
        url = f"http://{host}:{bound_port}/"
        print(f"Serving docs at {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    finally:
        server.server_close()
