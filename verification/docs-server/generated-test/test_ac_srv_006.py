# hotdocs-criterion: sha256:99b8a397101141cb27026b7591f244a4615d3b81edd1f2884b28c969c551158d
import http.client
import threading

import pytest

import docs_server


INDEX_BODY = b"<!doctype html><html><body><h1>AC-SRV-006 index marker</h1></body></html>"
CSS_BODY = b"body { color: red; }\n"
JS_BODY = b"console.log('hello');\n"
BIN_BODY = bytes(range(256))


def _main_type(content_type):
    assert content_type is not None
    return content_type.split(";", 1)[0].strip().lower()


def _normalize(content_type):
    assert content_type is not None
    parts = [p.strip().lower() for p in content_type.split(";")]
    return "; ".join(p.replace(" ", "") for p in parts if p)


@pytest.fixture
def server(tmp_path):
    (tmp_path / "index.html").write_bytes(INDEX_BODY)
    (tmp_path / "site.css").write_bytes(CSS_BODY)
    (tmp_path / "app.js").write_bytes(JS_BODY)
    (tmp_path / "data.bin").write_bytes(BIN_BODY)

    srv = docs_server.make_server(str(tmp_path), host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)


def _get(srv, path):
    host, port = srv.server_address[0], srv.server_address[1]
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        return resp.status, resp.getheader("Content-Type"), body
    finally:
        conn.close()


def test_ac_srv_006_content_types_and_query_fragment_ignored(server):
    status, ctype, body = _get(server, "/site.css")
    assert status == 200
    assert _main_type(ctype) == "text/css"
    assert body == CSS_BODY

    status, ctype, body = _get(server, "/app.js")
    assert status == 200
    assert _main_type(ctype) in (
        "text/javascript",
        "application/javascript",
        "application/x-javascript",
    )
    assert body == JS_BODY

    status, ctype, body = _get(server, "/data.bin")
    assert status == 200
    assert _main_type(ctype) == "application/octet-stream"
    assert body == BIN_BODY

    status, ctype, body = _get(server, "/index.html?x=1#frag")
    assert status == 200
    assert _normalize(ctype) == "text/html; charset=utf-8"
    assert body == INDEX_BODY