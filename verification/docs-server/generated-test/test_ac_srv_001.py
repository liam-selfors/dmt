# hotdocs-criterion: sha256:6486a511878920a0f26d6c714c0016850d919fc6cea6e618cd556545a4cea1e0
import http.client
import threading

import pytest

import docs_server


def _parse_content_type(value):
    parts = [p.strip() for p in (value or "").split(";")]
    media = parts[0].lower()
    params = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.strip().lower()] = v.strip().strip('"').lower()
    return media, params


@pytest.fixture
def served(tmp_path):
    (tmp_path / "index.html").write_bytes(b"<h1>x</h1>")
    (tmp_path / "graph.json").write_bytes(b"{}")
    server = docs_server.make_server(str(tmp_path), port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[0], server.server_address[1]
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


def test_ac_srv_001_get_and_head_serve_files_with_types_and_no_store(served):
    host, port = served

    status, headers, body = _request(host, port, "GET", "/")
    assert status == 200
    assert body == b"<h1>x</h1>"
    media, params = _parse_content_type(headers.get("content-type"))
    assert media == "text/html"
    assert params.get("charset") == "utf-8"
    assert "no-store" in headers.get("cache-control", "").lower()

    status, headers, body = _request(host, port, "GET", "/graph.json")
    assert status == 200
    assert body == b"{}"
    media, _params = _parse_content_type(headers.get("content-type"))
    assert media == "application/json"
    assert "no-store" in headers.get("cache-control", "").lower()

    status, headers, body = _request(host, port, "HEAD", "/")
    assert status == 200
    assert body == b""
    media, params = _parse_content_type(headers.get("content-type"))
    assert media == "text/html"
    assert params.get("charset") == "utf-8"
    assert "no-store" in headers.get("cache-control", "").lower()