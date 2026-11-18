# hotdocs-criterion: sha256:049041d5490659e5972d4676bf59435c47d4b07716e56dc645eff9003d47abdd
import http.client
import socket
import threading
import time

import pytest

import docs_server


INDEX_BYTES = b"hello world"  # 11 bytes


@pytest.fixture
def server(tmp_path):
    assert len(INDEX_BYTES) == 11
    (tmp_path / "index.html").write_bytes(INDEX_BYTES)
    srv = docs_server.make_server(str(tmp_path), port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)


def _host_port(srv):
    addr = srv.server_address
    return addr[0], addr[1]


def _request(srv, method, path):
    host, port = _host_port(srv)
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, headers, body
    finally:
        conn.close()


def _raw_head(srv):
    host, port = _host_port(srv)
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
    assert b"\r\n\r\n" in data, "no complete header block in HEAD reply: " + repr(data)
    head, _, rest = data.partition(b"\r\n\r\n")
    lines = head.decode("iso-8859-1").split("\r\n")
    status_line = lines[0]
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers.setdefault(name.strip().lower(), []).append(value.strip())
    return status_line, headers, rest


def test_ac_srv_005_headers_and_bodies(server):
    # GET /
    status, headers, body = _request(server, "GET", "/")
    assert status == 200
    assert headers.get("content-length") == "11"
    assert body == INDEX_BYTES
    assert headers.get("cache-control") == "no-store"

    # GET /missing -> 404
    status, headers, body = _request(server, "GET", "/missing")
    assert status == 404
    assert headers.get("content-length") == "0"
    assert body == b""
    assert headers.get("cache-control") == "no-store"
    assert "allow" not in headers

    # DELETE / -> 405
    status, headers, body = _request(server, "DELETE", "/")
    assert status == 405
    assert headers.get("content-length") == "0"
    assert body == b""
    assert headers.get("cache-control") == "no-store"
    assert headers.get("allow") == "GET, HEAD"

    # Raw HEAD /
    raw = _raw_head(server)
    status_line, raw_headers, rest = _parse_raw(raw)
    assert status_line.split(" ")[1] == "200", status_line
    assert raw_headers.get("content-length") == ["11"]
    assert raw_headers.get("cache-control") == ["no-store"]
    assert rest == b"", "bytes after HEAD header block: " + repr(rest)