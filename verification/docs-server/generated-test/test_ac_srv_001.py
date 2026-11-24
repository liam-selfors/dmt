# hotdocs-criterion: sha256:cf8765a94778c4bde259a6032375d18c30cdb971161cf40c09a3e5673f31c2f8
import http.client
import threading

import docs_server


INDEX_BODY = b"<h1>x</h1>"
GRAPH_BODY = b"{}"


def _normalize_content_type(value):
    parts = [p.strip().lower() for p in (value or "").split(";")]
    return "; ".join(p for p in parts if p)


def _request(host, port, method, path):
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, headers, body
    finally:
        conn.close()


def test_ac_srv_001_get_and_head_serve_files_with_types_and_no_store(tmp_path):
    (tmp_path / "index.html").write_bytes(INDEX_BODY)
    (tmp_path / "graph.json").write_bytes(GRAPH_BODY)

    server = docs_server.make_server(str(tmp_path), port=0)
    address = server.server_address
    host = address[0]
    port = address[1]
    if host in ("", "0.0.0.0"):
        host = "127.0.0.1"

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # GET /
        status, headers, body = _request(host, port, "GET", "/")
        assert status == 200
        assert body == INDEX_BODY
        assert _normalize_content_type(headers.get("content-type")) == "text/html; charset=utf-8"
        assert "no-store" in (headers.get("cache-control") or "").lower()

        # GET /graph.json
        status, headers, body = _request(host, port, "GET", "/graph.json")
        assert status == 200
        assert body == GRAPH_BODY
        media_type = _normalize_content_type(headers.get("content-type")).split(";")[0].strip()
        assert media_type == "application/json"
        assert "no-store" in (headers.get("cache-control") or "").lower()

        # HEAD /
        status, headers, body = _request(host, port, "HEAD", "/")
        assert status == 200
        assert body == b""
        assert _normalize_content_type(headers.get("content-type")) == "text/html; charset=utf-8"
        assert "no-store" in (headers.get("cache-control") or "").lower()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)