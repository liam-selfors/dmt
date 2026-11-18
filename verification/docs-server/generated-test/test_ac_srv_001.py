# hotdocs-criterion: sha256:57ebbba05fcb0403c6fc30d387a89ae259a072c8d094ff7937e2fc5f5eddf8e7
import http.client
import threading

import pytest

import docs_server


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


@pytest.fixture
def served(tmp_path):
    (tmp_path / "index.html").write_bytes(b"<h1>x</h1>")
    (tmp_path / "graph.json").write_bytes(b"{}")
    server = docs_server.make_server(str(tmp_path), port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        address = server.server_address
        host = address[0]
        port = address[1]
        if host in ("", "0.0.0.0"):
            host = "127.0.0.1"
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)


def test_ac_srv_001_get_and_head_serve_files_with_types_and_no_store(served):
    host, port = served

    status, headers, body = _request(host, port, "GET", "/")
    assert status == 200
    assert body == b"<h1>x</h1>"
    assert headers.get("content-type") == "text/html; charset=utf-8"
    assert headers.get("cache-control") == "no-store"

    status, headers, body = _request(host, port, "GET", "/graph.json")
    assert status == 200
    assert body == b"{}"
    assert headers.get("content-type") == "application/json"
    assert headers.get("cache-control") == "no-store"

    status, headers, body = _request(host, port, "HEAD", "/")
    assert status == 200
    assert body == b""
    assert headers.get("content-type") == "text/html; charset=utf-8"
    assert headers.get("cache-control") == "no-store"