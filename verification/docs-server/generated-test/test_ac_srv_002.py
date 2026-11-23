# hotdocs-criterion: sha256:58cf126e26a2565ce9d565ed7afec72893116cbd1a0a33612be97ee37d0138df
import http.client
import threading

import pytest

import docs_server


@pytest.fixture
def served(tmp_path):
    parent = tmp_path / "parent"
    directory = parent / "site"
    directory.mkdir(parents=True)
    (directory / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")
    sub = directory / "sub"
    sub.mkdir()
    (sub / "inner.html").write_text("<html>inner</html>", encoding="utf-8")
    (parent / "secret.txt").write_text("top secret", encoding="utf-8")

    server = docs_server.make_server(str(directory), host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[0], server.server_address[1]
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def request(host, port, method, path):
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        if method == "POST":
            conn.request(method, path, body=b"x", headers={"Content-Length": "1"})
        else:
            conn.request(method, path)
        response = conn.getresponse()
        status = response.status
        body = response.read()
        return status, body
    finally:
        conn.close()


def test_ac_srv_002_other_methods_and_bad_paths(served):
    host, port = served

    status, _ = request(host, port, "POST", "/")
    assert status == 405

    status, body = request(host, port, "GET", "/../secret.txt")
    assert status == 404
    assert b"top secret" not in body

    status, body = request(host, port, "GET", "/%2e%2e/secret.txt")
    assert status == 404
    assert b"top secret" not in body

    status, _ = request(host, port, "GET", "/missing")
    assert status == 404

    status, _ = request(host, port, "GET", "/sub/")
    assert status == 404