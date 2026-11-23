# hotdocs-criterion: sha256:7f4625641c5b74539323ee149c8163db6956d4c48400c46982f31e8b69474bee
import re
import socketserver
import time
import webbrowser

import docs_server


def _interrupt(self, *args, **kwargs):
    raise KeyboardInterrupt()


def test_ac_srv_004_run_prints_url_opens_browser_and_returns_on_interrupt(tmp_path, monkeypatch, capsys):
    (tmp_path / "index.html").write_text("<html><body>docs</body></html>", encoding="utf-8")

    # Make serve_forever raise KeyboardInterrupt immediately, at the class level
    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", _interrupt)

    # Also patch the instance returned by make_server, in case a subclass overrides it
    original_make_server = docs_server.make_server

    def patched_make_server(*args, **kwargs):
        server = original_make_server(*args, **kwargs)
        try:
            server.serve_forever = lambda *a, **k: _interrupt(server)
        except Exception:
            pass
        return server

    monkeypatch.setattr(docs_server, "make_server", patched_make_server)

    opened = []

    def fake_open(url, new=0, autoraise=True):
        opened.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    if hasattr(docs_server, "webbrowser"):
        monkeypatch.setattr(docs_server.webbrowser, "open", fake_open)

    result = docs_server.run(str(tmp_path), port=0, open_browser=True)
    assert result is None

    # Allow for an implementation that opens the browser from a short timer/thread
    deadline = time.time() + 5.0
    while not opened and time.time() < deadline:
        time.sleep(0.05)

    out = capsys.readouterr().out
    assert "Serving docs at http://127.0.0.1:" in out

    match = re.search(r"Serving docs at (http://127\.0\.0\.1:(\d+)/)", out)
    assert match is not None, out
    url = match.group(1)
    assert int(match.group(2)) > 0

    assert opened, "webbrowser.open was not called"
    assert url in opened