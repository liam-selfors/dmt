# hotdocs-criterion: sha256:2052e5a8956355dbf98cab7ae3e82a212d96bcc056465b7114c6f75f4b34ca0d
import http.client
import threading

import pytest

import docs_server


INDEX_BODY = b"<!doctype html><html><body><h1>Index page marker 7f3a</h1></body></html>"
CSS_BODY = b"body { color: red; }\n"
JS_BODY = b"console.log('hello');\n"
BIN_BODY = bytes(range(256))


@pytest.fixture
def served(tmp_path):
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


def _media_type(content_type):
    assert content_type is not None
    return content_type.split(";")[0].strip().lower()


def _normalize(content_type):
    assert content_type is not None
    return content_type.replace(" ", "").lower()


def test_ac_srv_006_content_types_and_query_fragment_ignored(served):
    host, port = served

    status, ctype, body = _get(host, port, "/site.css")
    assert status == 200
    assert _media_type(ctype) == "text/css"
    assert body == CSS_BODY

    status, ctype, body = _get(host, port, "/app.js")
    assert status == 200
    assert _media_type(ctype) in (
        "text/javascript",
        "application/javascript",
        "application/x-javascript",
    )
    assert body == JS_BODY

    status, ctype, body = _get(host, port, "/data.bin")
    assert status == 200
    assert _media_type(ctype) == "application/octet-stream"
    assert body == BIN_BODY

    status, ctype, body = _get(host, port, "/index.html?x=1#frag")
    assert status == 200
    assert _normalize(ctype) == "text/html;charset=utf-8"
    assert body == INDEX_BODY