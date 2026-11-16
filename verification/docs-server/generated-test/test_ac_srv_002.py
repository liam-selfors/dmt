import http.client
import os
import threading

import pytest

import docs_server


@pytest.fixture
def server_dir(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    (root / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")
    (root / "page.html").write_text("<html><body>page</body></html>", encoding="utf-8")
    sub = root / "sub"
    sub.mkdir()
    (sub / "inner.html").write_text("<html><body>inner</body></html>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("TOP SECRET", encoding="utf-8")
    return root


@pytest.fixture
def running_server(server_dir):
    server = docs_server.make_server(str(server_dir), host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _request(server, method, path):
    host, port = server.server_address[0], server.server_address[1]
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        if method == "POST":
            conn.request(method, path, body=b"", headers={"Content-Length": "0"})
        else:
            conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        return resp.status, body
    finally:
        conn.close()


def test_ac_srv_002_disallowed_method_and_bad_paths(running_server):
    cases = [
        ("POST", "/", 405),
        ("GET", "/../secret.txt", 404),
        ("GET", "/%2e%2e/secret.txt", 404),
        ("GET", "/missing", 404),
        ("GET", "/sub/", 404),
    ]
    results = []
    for method, path, expected in cases:
        status, body = _request(running_server, method, path)
        results.append((method, path, status, expected))
        if path.endswith("secret.txt"):
            assert b"TOP SECRET" not in body
    for method, path, status, expected in results:
        assert status == expected, (
            f"{method} {path}: expected {expected}, got {status}; all={results}"
        )