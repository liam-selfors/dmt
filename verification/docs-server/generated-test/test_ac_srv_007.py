# hotdocs-criterion: sha256:0ec301f74dacc91796461edac72b4d24c4bec0e3e65e88a1b7d9a9d103cf283f
import http.server
import re
import webbrowser

import docs_server


def test_ac_srv_007_run_prints_bound_port_and_closes_server(tmp_path, monkeypatch, capsys):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<html><body>hello</body></html>", encoding="utf-8")

    serve_calls = []
    close_calls = []
    browser_calls = []

    def fake_serve_forever(self, *args, **kwargs):
        try:
            serve_calls.append(self.server_address[1])
        except Exception:
            serve_calls.append(None)
        raise KeyboardInterrupt()

    def fake_server_close(self, *args, **kwargs):
        close_calls.append(1)
        try:
            self.socket.close()
        except Exception:
            pass

    def fake_browser_open(*args, **kwargs):
        browser_calls.append(args)
        return True

    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", fake_serve_forever)
    monkeypatch.setattr(http.server.ThreadingHTTPServer, "server_close", fake_server_close)
    monkeypatch.setattr(webbrowser, "open", fake_browser_open)
    monkeypatch.setattr(webbrowser, "open_new", fake_browser_open)
    monkeypatch.setattr(webbrowser, "open_new_tab", fake_browser_open)

    result = docs_server.run(str(site), port=0)
    assert result is None

    out = capsys.readouterr().out
    urls = re.findall(r"https?://\S+", out)
    assert urls, "no URL printed; stdout was: " + repr(out)

    url = urls[0].rstrip(".,;)\"'")
    match = re.fullmatch(r".*:(\d+)/", url)
    assert match is not None, "printed URL does not end with ':<n>/': " + repr(url)
    n = int(match.group(1))
    assert n > 0
    assert n != 0

    if serve_calls and serve_calls[0] is not None:
        assert n == serve_calls[0]

    assert len(close_calls) == 1
    assert browser_calls == []