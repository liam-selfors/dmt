# hotdocs-criterion: sha256:32f140107cebf7e20f098468d5fa24759f86cfdf29b830c84851abf24654f0ab
import http.server
import re
import webbrowser

import docs_server


def test_ac_srv_007_run_prints_bound_port_and_closes_server(tmp_path, monkeypatch, capsys):
    (tmp_path / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")

    close_calls = []
    original_server_close = http.server.ThreadingHTTPServer.server_close

    def fake_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt()

    def recording_server_close(self, *args, **kwargs):
        close_calls.append(self)
        return original_server_close(self)

    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", fake_serve_forever)
    monkeypatch.setattr(http.server.ThreadingHTTPServer, "server_close", recording_server_close)

    browser_calls = []

    def fake_open(*args, **kwargs):
        browser_calls.append(args)
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    monkeypatch.setattr(webbrowser, "open_new", fake_open)
    monkeypatch.setattr(webbrowser, "open_new_tab", fake_open)

    result = docs_server.run(str(tmp_path), port=0)
    assert result is None

    out = capsys.readouterr().out
    urls = re.findall(r"https?://\S+", out)
    assert urls, "no URL printed; stdout was: " + repr(out)

    url = urls[0].rstrip(".,;:)]}\"'")
    if not url.endswith("/"):
        # tolerate trailing punctuation only, never a missing slash
        assert False, "printed URL does not end with '/': " + repr(urls[0])
    match = re.search(r":(\d+)/$", url)
    assert match is not None, "printed URL does not end with ':<n>/': " + repr(url)
    port = int(match.group(1))
    assert port > 0
    assert port != 0

    assert len(close_calls) == 1