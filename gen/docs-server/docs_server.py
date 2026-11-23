"""Docs Server: a static, read-only HTTP server for a generated docs directory."""

import http.server
import mimetypes
import os
import urllib.parse
import webbrowser


def _content_type(path):
    lower = path.lower()
    if lower.endswith(".html"):
        return "text/html; charset=utf-8"
    if lower.endswith(".json"):
        return "application/json"
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"


def _make_handler(root):
    class _DocsHandler(http.server.BaseHTTPRequestHandler):
        def _resolve(self):
            raw_path = urllib.parse.urlsplit(self.path).path
            path = urllib.parse.unquote(raw_path)
            if path == "/":
                return os.path.join(root, "index.html")
            candidate = os.path.realpath(os.path.join(root, path.lstrip("/")))
            if os.path.commonpath([root, candidate]) != root:
                return None
            if not os.path.isfile(candidate):
                return None
            return candidate

        def _send_empty(self, status, allow=False):
            self.send_response(status)
            if allow:
                self.send_header("Allow", "GET, HEAD")
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _serve(self, send_body):
            target = self._resolve()
            if target is None:
                self._send_empty(404)
                return
            with open(target, "rb") as handle:
                data = handle.read()
            self.send_response(200)
            self.send_header("Content-Type", _content_type(target))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if send_body:
                self.wfile.write(data)

        def do_GET(self):
            self._serve(True)

        def do_HEAD(self):
            self._serve(False)

        def _method_not_allowed(self):
            self._send_empty(405, allow=True)

        def __getattr__(self, name):
            if name.startswith("do_"):
                return self._method_not_allowed
            raise AttributeError(name)

    return _DocsHandler


def make_server(directory, *, host="127.0.0.1", port=8080):
    root = os.path.realpath(directory)
    if not os.path.isfile(os.path.join(root, "index.html")):
        raise FileNotFoundError(os.path.join(directory, "index.html"))
    return http.server.ThreadingHTTPServer((host, port), _make_handler(root))


def run(directory, *, host="127.0.0.1", port=8080, open_browser=False):
    server = make_server(directory, host=host, port=port)
    try:
        bound_port = server.server_address[1]
        url = f"http://{host}:{bound_port}/"
        print(f"Serving docs at {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
