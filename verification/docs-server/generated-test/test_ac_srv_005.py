import http.client
import os
import socket
import threading
import time

import pytest

import docs_server


CONTENT = b"hello world"  # 11 bytes


@pytest.fixture
def served(tmp_path):
    assert len(CONTENT) == 11
    (tmp_path / "index.html").write_bytes(CONTENT)
    server = docs_server.make_server(str(tmp_path), port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        addr = server.server_address
        host, port = addr[0], addr[1]
        if host in ("0.0.0.0", ""):
            host = "127.0.0.1"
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
            ("HEAD / HTTP/1.1\r\nHost: %s:%d\r\n\r\n" % (host, port)).encode("ascii")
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
    assert b"\r\n\r\n" in data, "no complete header block received: %r" % data
    head, rest = data.split(b"\r\n\r\n", 1)
    lines = head.decode("iso-8859-1").split("\r\n")
    status_line = lines[0]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return status_line, headers, rest


def test_ac_srv_005_headers_and_bodies(served):
    host, port = served

    # GET /
    status, headers, body = _request(host, port, "GET", "/")
    assert status == 200
    assert headers.get("content-length") == "11"
    assert body == CONTENT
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
    data = _raw_head(host, port)
    status_line, headers, rest = _parse_raw(data)
    assert " 200" in status_line, status_line
    assert headers.get("content-length") == "11"
    assert headers.get("cache-control") == "no-store"
    assert rest == b"", "bytes after HEAD header block: %r" % rest