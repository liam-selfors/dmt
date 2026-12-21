# hotdocs-criterion: sha256:11b006285f72e5e49689f644c7ff293695f9fffa04fb51514150893274d1334a
import http.client
import threading

import pytest

import docs_server


INDEX_BODY = b"<!doctype html><html><head><title>Index</title></head><body>hello index</body></html>"
CSS_BODY = b"body { color: red; }\n"
JS_BODY = b"console.log('hi');\n"
BIN_BODY = bytes(range(256))


def _base_type(content_type):
    return content_type.split(";", 1)[0].strip().lower()


def _normalize(content_type):
    return content_type.replace(" ", "").lower()


@pytest.fixture
def served_dir(tmp_path):
    (tmp_path / "index.html").write_bytes(INDEX_BODY)
    (tmp_path / "site.css").write_bytes(CSS_BODY)
    (tmp_path / "app.js").write_bytes(JS_BODY)
    (tmp_path / "data.bin").write_bytes(BIN_BODY)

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


def test_ac_srv_006_content_types_and_query_fragment_ignored(served_dir):
    host, port = served_dir

    status, ctype, body = _get(host, port, "/site.css")
    assert status == 200
    assert ctype is not None
    assert _base_type(ctype) == "text/css"
    assert body == CSS_BODY

    status, ctype, body = _get(host, port, "/app.js")
    assert status == 200
    assert ctype is not None
    assert _base_type(ctype) in ("text/javascript", "application/javascript")
    assert body == JS_BODY

    status, ctype, body = _get(host, port, "/data.bin")
    assert status == 200
    assert ctype is not None
    assert _base_type(ctype) == "application/octet-stream"
    assert body == BIN_BODY

    status, ctype, body = _get(host, port, "/index.html?x=1#frag")
    assert status == 200
    assert ctype is not None
    assert _normalize(ctype) == "text/html;charset=utf-8"
    assert body == INDEX_BODY