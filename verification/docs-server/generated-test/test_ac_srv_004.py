# hotdocs-criterion: sha256:c20b96bbdc86be707bf2f015319ff0adb4364ac6253439150f8cafa24fcb84d4
import re
import socketserver
import time
import webbrowser

import docs_server


def test_ac_srv_004_run_prints_url_opens_browser_and_returns_on_interrupt(
    tmp_path, monkeypatch, capsys
):
    (tmp_path / "index.html").write_text("<html><body>docs</body></html>", encoding="utf-8")

    def fake_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", fake_serve_forever)

    opened = []

    def fake_open(url, *args, **kwargs):
        opened.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    if hasattr(docs_server, "webbrowser"):
        monkeypatch.setattr(docs_server.webbrowser, "open", fake_open)

    result = docs_server.run(str(tmp_path), port=0, open_browser=True)
    assert result is None

    # The browser may be opened from a helper thread or timer; allow it time.
    deadline = time.time() + 5.0
    while not opened and time.time() < deadline:
        time.sleep(0.05)

    out = capsys.readouterr().out
    assert "Serving docs at http://127.0.0.1:" in out

    match = re.search(r"Serving docs at (http://127\.0\.0\.1:(\d+)/?)", out)
    assert match is not None, out
    url = match.group(1)
    port = int(match.group(2))
    assert port > 0

    assert opened, "webbrowser.open was not called"
    assert url in opened or url.rstrip("/") + "/" in opened or url.rstrip("/") in opened, (
        url,
        opened,
    )