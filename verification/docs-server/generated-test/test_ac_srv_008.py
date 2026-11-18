# hotdocs-criterion: sha256:5d293d4d2c4c7ea7d57f35b06224cf17a6ce8bf0210361ca822dd468afa9f8a9
import http.server
import os
import re
import socketserver
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import pytest

import docs_server


URL_RE = re.compile(r"^Serving docs at http://127\.0\.0\.1:(\d+)/$")


def _import_root():
    module_file = Path(docs_server.__file__).resolve()
    if module_file.name == "__init__.py":
        return module_file.parent.parent
    return module_file.parent


def _make_site(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<html><body>hello</body></html>", encoding="utf-8")
    return site


def test_run_prints_bound_url_promptly_when_stdout_is_piped(tmp_path):
    site = _make_site(tmp_path)
    import_root = _import_root()

    script = (
        "import sys\n"
        "sys.path.insert(0, " + repr(str(import_root)) + ")\n"
        "import docs_server\n"
        "docs_server.run(" + repr(str(site)) + ", port=0)\n"
    )

    env = dict(os.environ)
    env.pop("PYTHONUNBUFFERED", None)

    proc = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        cwd=str(tmp_path),
        env=env,
    )
    result = {}

    def reader():
        result["line"] = proc.stdout.readline()

    try:
        t = threading.Thread(target=reader, daemon=True)
        t.start()
        t.join(5)
        still_running = proc.poll() is None
        assert "line" in result, "no stdout line received within 5 seconds while child is serving"
        assert still_running, "child exited before/while printing; it should still be serving"
        line = result["line"].decode("utf-8").rstrip("\r\n")
        m = URL_RE.match(line)
        assert m, "unexpected first stdout line: " + repr(line)
        port = int(m.group(1))
        assert port != 0
        assert 0 < port < 65536
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()


def test_run_does_not_open_browser_by_default(tmp_path, monkeypatch, capsys):
    site = _make_site(tmp_path)

    calls = []

    def fake_open(*args, **kwargs):
        calls.append(("open", args, kwargs))
        return True

    def fake_open_new(*args, **kwargs):
        calls.append(("open_new", args, kwargs))
        return True

    def fake_open_new_tab(*args, **kwargs):
        calls.append(("open_new_tab", args, kwargs))
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    monkeypatch.setattr(webbrowser, "open_new", fake_open_new)
    monkeypatch.setattr(webbrowser, "open_new_tab", fake_open_new_tab)

    def interrupted_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", interrupted_serve_forever)
    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", interrupted_serve_forever)

    try:
        docs_server.run(str(site), port=0)
    except KeyboardInterrupt:
        pytest.fail("run() let KeyboardInterrupt propagate instead of ending cleanly")

    assert calls == [], "webbrowser was called without open_browser: " + repr(calls)

    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.strip()]
    assert lines, "run() printed nothing"
    m = URL_RE.match(lines[0].rstrip("\r"))
    assert m, "unexpected first stdout line: " + repr(lines[0])
    assert int(m.group(1)) != 0