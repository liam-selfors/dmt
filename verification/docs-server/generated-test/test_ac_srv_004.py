# hotdocs-criterion: sha256:3b625edb3b00f357c8a08951f4104b744305bc920f235fa521885ae17cced703
import http.server
import re
import socketserver
import time
import webbrowser

import docs_server


def test_ac_srv_004_run_prints_url_opens_browser_and_returns(tmp_path, monkeypatch, capsys):
    directory = tmp_path / "site"
    directory.mkdir()
    (directory / "index.html").write_text("<html><body>docs</body></html>", encoding="utf-8")

    def interrupted_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", interrupted_serve_forever)
    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", interrupted_serve_forever)

    opened = []

    def recording_open(url, *args, **kwargs):
        opened.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", recording_open)
    if hasattr(docs_server, "webbrowser"):
        target = getattr(docs_server, "webbrowser")
        if target is not webbrowser and hasattr(target, "open"):
            monkeypatch.setattr(target, "open", recording_open)
    if getattr(docs_server, "open", None) is webbrowser.__dict__.get("open"):
        monkeypatch.setattr(docs_server, "open", recording_open)

    result = docs_server.run(str(directory), port=0, open_browser=True)
    assert result is None

    deadline = time.time() + 2.0
    while not opened and time.time() < deadline:
        time.sleep(0.02)

    out = capsys.readouterr().out
    assert "Serving docs at http://127.0.0.1:" in out

    match = re.search(r"Serving docs at (http://127\.0\.0\.1:\d+/?)", out)
    assert match is not None, out
    url = match.group(1)
    port_text = url[len("http://127.0.0.1:"):].rstrip("/")
    assert port_text.isdigit()

    assert opened, "webbrowser.open was not called"
    assert url in opened, (url, opened)