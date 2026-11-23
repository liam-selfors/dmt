# hotdocs-criterion: sha256:11f824f517990ef008a5f740748ba8b4dd8f192ac6897ee1dfb1cd5161adde96
import http.client
import threading

import pytest

import docs_server


HTML_BODY = "<h1>x</h1>"
JSON_BODY = "{}"


def _norm_ct(value):
    return ";".join(part.strip() for part in (value or "").lower().split(";"))


def _media_type(value):
    return (value or "").split(";")[0].strip().lower()


@pytest.fixture
def served(tmp_path):
    (tmp_path / "index.html").write_bytes(HTML_BODY.encode("utf-8"))
    (tmp_path / "graph.json").write_bytes(JSON_BODY.encode("utf-8"))
    server = docs_server.make_server(str(tmp_path), port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[0], server.server_address[1]
        if not host or host == "0.0.0.0":
            host = "127.0.0.1"
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _request(host, port, method, path):
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, headers, body
    finally:
        conn.close()


def test_get_root_serves_index_html(served):
    host, port = served
    status, headers, body = _request(host, port, "GET", "/")
    assert status == 200
    assert body == HTML_BODY.encode("utf-8")
    assert _norm_ct(headers.get("content-type")) == "text/html;charset=utf-8"
    assert "no-store" in headers.get("cache-control", "").lower()


def test_get_graph_json(served):
    host, port = served
    status, headers, body = _request(host, port, "GET", "/graph.json")
    assert status == 200
    assert body == JSON_BODY.encode("utf-8")
    assert _media_type(headers.get("content-type")) == "application/json"
    assert "no-store" in headers.get("cache-control", "").lower()


def test_head_root_has_headers_without_body(served):
    host, port = served
    status, headers, body = _request(host, port, "HEAD", "/")
    assert status == 200
    assert body == b""
    assert _norm_ct(headers.get("content-type")) == "text/html;charset=utf-8"
    assert "no-store" in headers.get("cache-control", "").lower()