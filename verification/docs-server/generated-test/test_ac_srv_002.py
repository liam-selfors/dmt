# hotdocs-criterion: sha256:d169c524c8fe1439fc9bae9be288916ebc594d3f5a074bc5d251d967dc3eb2e8
import http.client
import threading

import docs_server


def _request(host, port, method, path):
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        if method == "POST":
            conn.request(method, path, body=b"x=1", headers={"Content-Type": "application/x-www-form-urlencoded"})
        else:
            conn.request(method, path)
        resp = conn.getresponse()
        resp.read()
        return resp.status
    finally:
        conn.close()


def test_ac_srv_002_rejected_requests(tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()
    served = parent / "site"
    served.mkdir()
    (served / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")
    (served / "sub").mkdir()
    (served / "sub" / "page.html").write_text("<html>sub</html>", encoding="utf-8")
    (parent / "secret.txt").write_text("top secret", encoding="utf-8")

    server = docs_server.make_server(str(served), host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[0], server.server_address[1]

        assert _request(host, port, "POST", "/") == 405
        assert _request(host, port, "GET", "/../secret.txt") == 404
        assert _request(host, port, "GET", "/%2e%2e/secret.txt") == 404
        assert _request(host, port, "GET", "/missing") == 404
        assert _request(host, port, "GET", "/sub/") == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)