# hotdocs-criterion: sha256:8993d942c3256e2eeecb22db90fcc83330e3604c93835ccfa09565a0b18ba239
import http.client
import socket
import threading
import time

import pytest

import docs_server


BODY = b"hello world"  # 11 bytes


@pytest.fixture
def served(tmp_path):
    (tmp_path / "index.html").write_bytes(BODY)
    assert len(BODY) == 11
    server = docs_server.make_server(str(tmp_path), port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        address = server.server_address
        yield address[0], address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def request(host, port, method, path):
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, headers, body
    finally:
        conn.close()


def raw_head(host, port):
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


def parse_raw(data):
    assert b"\r\n\r\n" in data, data
    head, _, rest = data.partition(b"\r\n\r\n")
    lines = head.decode("iso-8859-1").split("\r\n")
    status_line = lines[0]
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    return status_line, headers, rest


def test_ac_srv_005_headers_and_bodies(served):
    host, port = served

    get_status, get_headers, get_body = request(host, port, "GET", "/")
    nf_status, nf_headers, nf_body = request(host, port, "GET", "/missing")
    na_status, na_headers, na_body = request(host, port, "DELETE", "/")
    raw = raw_head(host, port)
    head_status_line, head_headers, head_rest = parse_raw(raw)

    # GET /
    assert get_status == 200
    assert get_headers.get("content-length") == "11"
    assert get_body == BODY
    assert get_headers.get("cache-control") == "no-store"

    # raw HEAD /
    assert " 200" in head_status_line
    assert head_headers.get("content-length") == "11"
    assert head_rest == b""
    assert head_headers.get("cache-control") == "no-store"

    # 404
    assert nf_status == 404
    assert nf_headers.get("content-length") == "0"
    assert nf_body == b""
    assert nf_headers.get("cache-control") == "no-store"
    assert "allow" not in nf_headers

    # 405
    assert na_status == 405
    assert na_headers.get("content-length") == "0"
    assert na_body == b""
    assert na_headers.get("cache-control") == "no-store"
    assert na_headers.get("allow") == "GET, HEAD"