import http.client
import os
import threading

import pytest

import docs_server


INDEX_BODY = b"<!doctype html><html><head><title>Docs</title></head><body>INDEX-MARKER-12345</body></html>"
CSS_BODY = b"body { color: red; }\n"
JS_BODY = b"console.log('hello');\n"
BIN_BODY = bytes(range(256))


@pytest.fixture
def served_dir(tmp_path):
    with open(os.path.join(tmp_path, "index.html"), "wb") as f:
        f.write(INDEX_BODY)
    with open(os.path.join(tmp_path, "site.css"), "wb") as f:
        f.write(CSS_BODY)
    with open(os.path.join(tmp_path, "app.js"), "wb") as f:
        f.write(JS_BODY)
    with open(os.path.join(tmp_path, "data.bin"), "wb") as f:
        f.write(BIN_BODY)

    server = docs_server.make_server(str(tmp_path), host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[0], server.server_address[1]
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _get(host, port, path):
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        return resp.status, resp.getheader("Content-Type"), body
    finally:
        conn.close()


def _base_type(content_type):
    assert content_type is not None
    return content_type.split(";", 1)[0].strip().lower()


def _normalize(content_type):
    assert content_type is not None
    return "".join(content_type.split()).lower()


def test_content_types_and_query_fragment_ignored(served_dir):
    host, port = served_dir

    status, ctype, body = _get(host, port, "/site.css")
    assert status == 200
    assert _base_type(ctype) == "text/css"
    assert body == CSS_BODY

    status, ctype, body = _get(host, port, "/app.js")
    assert status == 200
    assert _base_type(ctype) in ("text/javascript", "application/javascript")
    assert body == JS_BODY

    status, ctype, body = _get(host, port, "/data.bin")
    assert status == 200
    assert _base_type(ctype) == "application/octet-stream"
    assert body == BIN_BODY

    status, ctype, body = _get(host, port, "/index.html?x=1#frag")
    assert status == 200
    assert _normalize(ctype) == "text/html;charset=utf-8"
    assert body == INDEX_BODY