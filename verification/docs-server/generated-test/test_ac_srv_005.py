# hotdocs-criterion: sha256:39277fbd096f6e21a711d6ab24f7cb04b45065237c251b2a1daa91c15a879679
"""AC-SRV-005: every response carries Cache-Control: no-store and Content-Length;
HEAD sends no body; 404/405 have empty bodies; 405 has Allow, 404 does not."""

import http.client
import socket
import threading
import time

import pytest

import docs_server


INDEX_BYTES = b"hello world"  # 11 bytes


@pytest.fixture
def served(tmp_path):
    assert len(INDEX_BYTES) == 11
    (tmp_path / "index.html").write_bytes(INDEX_BYTES)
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
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, headers, body
    finally:
        conn.close()


def _raw_head(host, port):
    sock = socket.create_connection((host, port), timeout=5)
    data = b""
    try:
        sock.sendall(
            b"HEAD / HTTP/1.1\r\nHost: " + host.encode("ascii") + b"\r\n\r\n"
        )
        deadline = time.monotonic() + 1.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(remaining)
            try:
                chunk = sock.recv(65536)
            except socket.timeout:
                break
            except OSError:
                break
            if not chunk:
                break
            data += chunk
    finally:
        sock.close()
    return data


def _parse_raw(data):
    assert b"\r\n\r\n" in data, "no complete header block in raw HEAD reply: " + repr(data)
    head, after = data.split(b"\r\n\r\n", 1)
    lines = head.decode("iso-8859-1").split("\r\n")
    status_line = lines[0]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            name, value = line.split(":", 1)
            headers[name.strip().lower()] = value.strip()
    return status_line, headers, after


def test_ac_srv_005_headers_and_bodies(served):
    host, port = served

    # GET /
    status, headers, body = _request(host, port, "GET", "/")
    assert status == 200
    assert headers.get("content-length") == "11"
    assert body == INDEX_BYTES
    assert headers.get("cache-control") == "no-store"

    # GET /missing -> 404
    status, headers, body = _request(host, port, "GET", "/missing")
    assert status == 404
    assert headers.get("content-length") == "0"
    assert body == b""
    assert headers.get("cache-control") == "no-store"
    assert "allow" not in headers

    # DELETE / -> 405
    status, headers, body = _request(host, port, "DELETE", "/")
    assert status == 405
    assert headers.get("content-length") == "0"
    assert body == b""
    assert headers.get("cache-control") == "no-store"
    assert headers.get("allow") == "GET, HEAD"

    # Raw HEAD /
    raw = _raw_head(host, port)
    status_line, headers, after = _parse_raw(raw)
    assert status_line.split(" ")[1] == "200", status_line
    assert headers.get("content-length") == "11"
    assert headers.get("cache-control") == "no-store"
    assert after == b"", "bytes after HEAD header block: " + repr(after)