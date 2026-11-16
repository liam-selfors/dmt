import docs_server

import http.server
import re


def test_run_prints_bound_port_and_closes_server(tmp_path, monkeypatch, capsys):
    (tmp_path / "index.html").write_text("<html><body>ok</body></html>")

    close_calls = []
    bound_ports = []
    original_close = http.server.ThreadingHTTPServer.server_close

    def fake_serve_forever(self, *args, **kwargs):
        bound_ports.append(self.server_address[1])
        raise KeyboardInterrupt()

    def fake_server_close(self):
        close_calls.append(self.server_address)
        # Release the real socket so the test does not leak it.
        original_close(self)

    monkeypatch.setattr(
        http.server.ThreadingHTTPServer, "serve_forever", fake_serve_forever
    )
    monkeypatch.setattr(
        http.server.ThreadingHTTPServer, "server_close", fake_server_close
    )

    result = docs_server.run(str(tmp_path), port=0)
    assert result is None

    out = capsys.readouterr().out
    urls = re.findall(r"https?://\S+", out)
    assert urls, f"no URL printed; stdout was: {out!r}"
    url = urls[-1].rstrip(".,;)'\"")
    match = re.search(r":(\d+)/$", url)
    assert match, f"printed URL {url!r} does not end with ':<n>/'"
    n = int(match.group(1))
    assert n > 0
    assert n != 0

    if bound_ports:
        assert n == bound_ports[0]

    assert len(close_calls) == 1