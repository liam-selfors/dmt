# hotdocs-criterion: sha256:9bb6b37461b086789f0e961a915d8ec02de4d46c0d5a62d4faf6f945b7605086
import http.client
import socket
import threading
import time

import pytest

import docs_server


@pytest.fixture
def served(tmp_path):
    index = tmp_path / "index.html"
    index.write_bytes(b"hello world")
    assert index.stat().st_size == 11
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
        request = "HEAD / HTTP/1.1\r\nHost: " + host + ":" + str(port) + "\r\n\r\n"
        sock.sendall(request.encode("ascii"))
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
    assert b"\r\n\r\n" in data, data
    head, rest = data.split(b"\r\n\r\n", 1)
    lines = head.decode("iso-8859-1").split("\r\n")
    status_line = lines[0]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            name, value = line.split(":", 1)
            headers[name.strip().lower()] = value.strip()
    return status_line, headers, rest


def _no_store(headers):
    assert "cache-control" in headers, headers
    directives = [d.strip().lower() for d in headers["cache-control"].split(",")]
    assert "no-store" in directives, headers["cache-control"]


def test_ac_srv_005_headers_and_bodies(served):
    host, port = served

    status, headers, body = _request(host, port, "GET", "/")
    assert status == 200
    assert headers.get("content-length") == "11"
    assert body == b"hello world"
    _no_store(headers)

    raw = _raw_head(host, port)
    status_line, head_headers, rest = _parse_raw(raw)
    assert " 200" in status_line, status_line
    assert head_headers.get("content-length") == "11"
    assert rest == b""
    _no_store(head_headers)

    status, headers, body = _request(host, port, "GET", "/missing")
    assert status == 404
    assert headers.get("content-length") == "0"
    assert body == b""
    _no_store(headers)
    assert "allow" not in headers

    status, headers, body = _request(host, port, "DELETE", "/")
    assert status == 405
    assert headers.get("content-length") == "0"
    assert body == b""
    _no_store(headers)
    assert headers.get("allow") == "GET, HEAD"