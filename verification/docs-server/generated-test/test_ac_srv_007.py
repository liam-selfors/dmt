# hotdocs-criterion: sha256:0e9aa391618ec52680bcaa177964ed367dbcd9361a6e4a07d12da2e434c0f3da
import http.server
import re
import webbrowser
from unittest import mock

import docs_server


def test_ac_srv_007_run_prints_bound_port_and_closes_server(tmp_path, capsys):
    (tmp_path / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")

    close_calls = []
    original_server_close = http.server.ThreadingHTTPServer.server_close

    def fake_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt()

    def recording_server_close(self, *args, **kwargs):
        close_calls.append(self)
        return original_server_close(self, *args, **kwargs)

    browser_calls = []

    def fake_browser_open(*args, **kwargs):
        browser_calls.append(args)
        return True

    with mock.patch.object(
        http.server.ThreadingHTTPServer, "serve_forever", fake_serve_forever
    ), mock.patch.object(
        http.server.ThreadingHTTPServer, "server_close", recording_server_close
    ), mock.patch.object(
        webbrowser, "open", fake_browser_open
    ), mock.patch.object(
        webbrowser, "open_new", fake_browser_open
    ), mock.patch.object(
        webbrowser, "open_new_tab", fake_browser_open
    ):
        result = docs_server.run(str(tmp_path), port=0)

    assert result is None

    captured = capsys.readouterr()
    output = captured.out
    urls = re.findall(r"https?://\S+", output)
    assert urls, "no URL printed; stdout was: " + repr(output)
    url = urls[0].rstrip(".,;)'\"")

    match = re.search(r":(\d+)/$", url)
    assert match is not None, "URL does not end with ':<n>/': " + repr(url)
    port = int(match.group(1))
    assert port > 0
    assert port != 0

    assert len(close_calls) == 1, "server_close called " + repr(len(close_calls)) + " times"