"""Docs Server: a static, read-only HTTP server for a generated docs directory."""

import http.server
import mimetypes
import os
import urllib.parse
import webbrowser


class _DocsHandler(http.server.BaseHTTPRequestHandler):
    root = ""

    def __getattr__(self, name):
        if name.startswith("do_"):
            return self._method_not_allowed
        raise AttributeError(name)

    def _method_not_allowed(self):
        self.send_response(405)
        self.send_header("Allow", "GET, HEAD")
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _not_found(self):
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _resolve(self):
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if path == "/":
            path = "/index.html"
        full = os.path.realpath(os.path.join(self.root, path.lstrip("/")))
        if os.path.commonpath([self.root, full]) != self.root:
            return None
        if not os.path.isfile(full):
            return None
        return full

    def _content_type(self, full):
        if full.endswith(".html"):
            return "text/html; charset=utf-8"
        if full.endswith(".json"):
            return "application/json"
        guessed = mimetypes.guess_type(full)[0]
        if guessed is None:
            return "application/octet-stream"
        return guessed

    def _serve(self, send_body):
        full = self._resolve()
        if full is None:
            self._not_found()
            return
        with open(full, "rb") as fh:
            data = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", self._content_type(full))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if send_body:
            self.wfile.write(data)

    def do_GET(self):
        self._serve(True)

    def do_HEAD(self):
        self._serve(False)


def make_server(directory, *, host="127.0.0.1", port=8080):
    root = os.path.realpath(directory)
    if not os.path.isfile(os.path.join(root, "index.html")):
        raise FileNotFoundError(os.path.join(directory, "index.html"))
    handler = type("DocsHandler", (_DocsHandler,), {"root": root})
    return http.server.ThreadingHTTPServer((host, port), handler)


def run(directory, *, host="127.0.0.1", port=8080, open_browser=False):
    server = make_server(directory, host=host, port=port)
    try:
        url = "http://%s:%d/" % (host, server.server_address[1])
        print("Serving docs at %s" % url, flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    finally:
        server.server_close()
