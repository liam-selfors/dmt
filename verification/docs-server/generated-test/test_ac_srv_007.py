# hotdocs-criterion: sha256:a87f1898b43eafa154f78fd94a4d615dc275096249a442ae05a9641e443e1469
import re
import socketserver
import webbrowser

import docs_server


def test_ac_srv_007_run_prints_bound_port_and_closes_server(tmp_path, monkeypatch, capsys):
    (tmp_path / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")

    serve_calls = []
    close_calls = []

    original_server_close = socketserver.TCPServer.server_close

    def fake_serve_forever(self, poll_interval=0.5):
        serve_calls.append(self)
        raise KeyboardInterrupt()

    def recording_server_close(self):
        close_calls.append(self)
        # Release the real socket so the test does not leak it.
        original_server_close(self)

    browser_calls = []

    def fake_browser_open(*args, **kwargs):
        browser_calls.append((args, kwargs))
        return True

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", fake_serve_forever)
    monkeypatch.setattr(socketserver.TCPServer, "server_close", recording_server_close)
    monkeypatch.setattr(webbrowser, "open", fake_browser_open)
    monkeypatch.setattr(webbrowser, "open_new", fake_browser_open)
    monkeypatch.setattr(webbrowser, "open_new_tab", fake_browser_open)

    result = docs_server.run(str(tmp_path), port=0)

    assert result is None
    assert len(serve_calls) == 1

    out = capsys.readouterr().out
    urls = re.findall(r"https?://\S+", out)
    assert urls, "no URL printed; output was: " + repr(out)
    url = urls[0]
    match = re.search(r":(\d+)/$", url)
    assert match is not None, "printed URL does not end with ':<n>/': " + repr(url)
    port = int(match.group(1))
    assert port > 0
    assert port != 0

    assert len(close_calls) == 1
    assert browser_calls == []