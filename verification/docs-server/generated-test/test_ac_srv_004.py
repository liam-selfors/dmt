# hotdocs-criterion: sha256:021deb15a04ca34f0d104eb6e3ad69dd76cbcdca4d30450667bb6a1e8a29d2e1
import re
import socketserver
import time
import webbrowser

import docs_server


def test_ac_srv_004_run_prints_url_opens_browser_and_returns_on_interrupt(
    tmp_path, monkeypatch, capsys
):
    site = tmp_path / "docs"
    site.mkdir()
    (site / "index.html").write_text("<html><body>docs</body></html>", encoding="utf-8")

    def fake_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt()

    # ThreadingHTTPServer inherits serve_forever from socketserver.BaseServer.
    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", fake_serve_forever)

    opened = []

    def fake_open(url, *args, **kwargs):
        opened.append(url)
        return True

    def fake_noop(url, *args, **kwargs):
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    # Never launch a real browser through any other entry point.
    monkeypatch.setattr(webbrowser, "open_new", fake_noop)
    monkeypatch.setattr(webbrowser, "open_new_tab", fake_noop)
    if hasattr(docs_server, "webbrowser") and docs_server.webbrowser is not webbrowser:
        monkeypatch.setattr(docs_server.webbrowser, "open", fake_open, raising=False)

    result = docs_server.run(str(site), port=0, open_browser=True)
    assert result is None

    # Allow for a browser opener scheduled on a background thread/timer.
    deadline = time.monotonic() + 5.0
    while not opened and time.monotonic() < deadline:
        time.sleep(0.05)

    out = capsys.readouterr().out
    assert "Serving docs at http://127.0.0.1:" in out

    match = re.search(r"Serving docs at (http://127\.0\.0\.1:\d+/)", out)
    assert match is not None, out
    url = match.group(1)
    port = int(url.rsplit(":", 1)[1].rstrip("/"))
    assert port > 0

    assert opened, "webbrowser.open was not called"
    assert url in opened