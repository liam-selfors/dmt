import re
import socketserver
import http.server
import webbrowser

import docs_server


def test_run_prints_url_opens_browser_and_returns_on_interrupt(tmp_path, monkeypatch, capsys):
    (tmp_path / "index.html").write_text("<html><body>docs</body></html>", encoding="utf-8")

    serve_calls = []

    def fake_serve_forever(self, *args, **kwargs):
        serve_calls.append(self)
        raise KeyboardInterrupt()

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", fake_serve_forever)
    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", fake_serve_forever, raising=False)

    opened = []

    def fake_open(url, *args, **kwargs):
        opened.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    if hasattr(docs_server, "open") and getattr(docs_server, "open") is not fake_open:
        # In case the module imported `from webbrowser import open`.
        if getattr(docs_server, "open").__module__ == "webbrowser":
            monkeypatch.setattr(docs_server, "open", fake_open)

    result = docs_server.run(str(tmp_path), port=0, open_browser=True)

    assert result is None
    assert serve_calls, "serve_forever was never invoked"

    out = capsys.readouterr().out
    assert "Serving docs at http://127.0.0.1:" in out

    match = re.search(r"Serving docs at (http://127\.0\.0\.1:(\d+)/?)", out)
    assert match is not None, out
    url = match.group(1)
    port = int(match.group(2))
    assert port > 0

    assert len(opened) >= 1, "webbrowser.open was not called"
    assert opened[0] == url