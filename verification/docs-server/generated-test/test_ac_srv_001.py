import docs_server

import http.client
import os
import threading

import pytest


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


def _norm_ct(value):
    return value.replace(" ", "").lower()


def test_get_root_serves_index_html(served):
    host, port = served
    status, headers, body = _request(host, port, "GET", "/")
    assert status == 200
    assert body == b"<h1>x</h1>"
    assert _norm_ct(headers.get("content-type", "")) == "text/html;charset=utf-8"
    assert "no-store" in headers.get("cache-control", "")


def test_get_graph_json(served):
    host, port = served
    status, headers, body = _request(host, port, "GET", "/graph.json")
    assert status == 200
    assert body == b"{}"
    ct = headers.get("content-type", "").split(";")[0].strip().lower()
    assert ct == "application/json"
    assert "no-store" in headers.get("cache-control", "")


def test_head_root_no_body(served):
    host, port = served
    status, headers, body = _request(host, port, "HEAD", "/")
    assert status == 200
    assert body == b""
    assert _norm_ct(headers.get("content-type", "")) == "text/html;charset=utf-8"
    assert "no-store" in headers.get("cache-control", "")