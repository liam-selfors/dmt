# hotdocs-criterion: sha256:30cdde350c38637ce4420015200fcf493040a1e68dedebcb5d503bfa7ef96568
import os
import queue
import re
import socketserver
import subprocess
import sys
import threading
import urllib.request
import webbrowser
import http.server
from pathlib import Path

import docs_server


def _import_root():
    module_file = Path(docs_server.__file__).resolve()
    if module_file.name == "__init__.py":
        return module_file.parent.parent
    return module_file.parent


def _make_docs_dir(tmp_path):
    d = tmp_path / "site"
    d.mkdir()
    (d / "index.html").write_text("<html><body>hello docs</body></html>", encoding="utf-8")
    return d


def test_ac_srv_008_prints_bound_url_flushed_and_no_browser(tmp_path, monkeypatch, capsys):
    # Part 1: child process with stdout piped (not a terminal).
    docs_dir = _make_docs_dir(tmp_path)
    script_path = tmp_path / "child_run.py"
    script = (
        "import sys\n"
        "sys.path.insert(0, " + repr(str(_import_root())) + ")\n"
        "import docs_server\n"
        "docs_server.run(" + repr(str(docs_dir)) + ", port=0)\n"
    )
    script_path.write_text(script, encoding="utf-8")

    env = dict(os.environ)
    env.pop("PYTHONUNBUFFERED", None)

    proc = subprocess.Popen(
        [sys.executable, str(script_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        cwd=str(tmp_path),
        env=env,
    )
    lines = queue.Queue()

    def reader():
        try:
            lines.put(proc.stdout.readline())
        except Exception as exc:  # pragma: no cover
            lines.put(exc)

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        try:
            raw = lines.get(timeout=5)
        except queue.Empty:
            raw = None
        assert raw is not None, "no stdout line received within 5 seconds while child serving"
        assert not isinstance(raw, Exception), raw
        assert proc.poll() is None, "child exited instead of serving"
        line = raw.decode("utf-8").rstrip("\r\n")
        m = re.fullmatch(r"Serving docs at http://127\.0\.0\.1:(\d+)/", line)
        assert m is not None, "unexpected first line: " + repr(line)
        port = int(m.group(1))
        assert port != 0
        # The printed port is the one actually bound.
        with urllib.request.urlopen("http://127.0.0.1:" + str(port) + "/index.html", timeout=5) as resp:
            body = resp.read().decode("utf-8")
        assert "hello docs" in body
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        proc.stdout.close()
        proc.stderr.close()

    # Part 2: in-process run without open_browser; browser must not open.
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

    def raising_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", raising_serve_forever)
    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", raising_serve_forever, raising=False)

    try:
        docs_server.run(str(docs_dir), port=0)
    except KeyboardInterrupt:
        pass

    assert calls == []