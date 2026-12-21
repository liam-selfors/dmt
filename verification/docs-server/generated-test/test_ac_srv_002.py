# hotdocs-criterion: sha256:dd0f71d0fdbb44c2ef3fbf416e4e77278b6e132068aa2e72287089f4cb74844a
import http.client
import threading

import pytest

import docs_server


def _request(host, port, method, path):
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        if method == "POST":
            conn.request(method, path, body=b"", headers={"Content-Length": "0"})
        else:
            conn.request(method, path)
        resp = conn.getresponse()
        resp.read()
        return resp.status
    finally:
        conn.close()


@pytest.fixture
def served(tmp_path):
    parent = tmp_path
    directory = parent / "site"
    directory.mkdir()
    (directory / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")
    (directory / "manifest.json").write_text("{}", encoding="utf-8")
    sub = directory / "sub"
    sub.mkdir()
    (sub / "index.html").write_text("<html><body>sub</body></html>", encoding="utf-8")
    (parent / "secret.txt").write_text("top secret", encoding="utf-8")

    server = docs_server.make_server(str(directory), host="127.0.0.1", port=0)
    address = server.server_address
    host, port = address[0], address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)


def test_ac_srv_002_disallowed_method_and_bad_paths(served):
    host, port = served

    statuses = [
        _request(host, port, "POST", "/"),
        _request(host, port, "GET", "/../secret.txt"),
        _request(host, port, "GET", "/%2e%2e/secret.txt"),
        _request(host, port, "GET", "/missing"),
        _request(host, port, "GET", "/sub/"),
    ]

    assert statuses == [405, 404, 404, 404, 404]