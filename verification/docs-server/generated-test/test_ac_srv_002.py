# hotdocs-criterion: sha256:16c18336ebf2b6e47a59f6b614cfa2eb2bdb37d40478d6b01bfb275f4f2a5c80
import http.client
import threading

import pytest

import docs_server


@pytest.fixture
def served(tmp_path):
    root = tmp_path / "site"
    root.mkdir()
    (root / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "page.html").write_text("<html>sub</html>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("top secret", encoding="utf-8")

    server = docs_server.make_server(str(root), host="127.0.0.1", port=0)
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
        headers = {}
        body = None
        if method == "POST":
            body = b""
            headers["Content-Length"] = "0"
        conn.putrequest(method, path, skip_accept_encoding=True)
        for k, v in headers.items():
            conn.putheader(k, v)
        conn.endheaders()
        if body:
            conn.send(body)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, data
    finally:
        conn.close()


def test_ac_srv_002_disallowed_method_and_bad_paths(served):
    host, port = served

    status, _ = _request(host, port, "POST", "/")
    assert status == 405

    status, data = _request(host, port, "GET", "/../secret.txt")
    assert status == 404
    assert b"top secret" not in data

    status, data = _request(host, port, "GET", "/%2e%2e/secret.txt")
    assert status == 404
    assert b"top secret" not in data

    status, _ = _request(host, port, "GET", "/missing")
    assert status == 404

    status, _ = _request(host, port, "GET", "/sub/")
    assert status == 404