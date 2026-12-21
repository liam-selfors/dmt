# hotdocs-criterion: sha256:e97cedcdbcae9ee793c28631cb2bac4365205b97d2c1b7354ba60006cd16b8c5
import http.server
import os
import re
import socketserver
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import docs_server


def _module_search_root():
    module_file = Path(docs_server.__file__).resolve()
    if module_file.name == "__init__.py":
        return module_file.parent.parent
    return module_file.parent


def _write_site(directory):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "index.html").write_text(
        "<!doctype html><html><body>docs</body></html>\n", encoding="utf-8"
    )


def test_ac_srv_008_prints_bound_url_flushed_and_no_browser_by_default(tmp_path, monkeypatch):
    # Part 1: child process with stdout piped (not a terminal).
    site = tmp_path / "site"
    _write_site(site)

    search_path = [str(_module_search_root())] + [p for p in sys.path if p]
    child_code = (
        "import sys\n"
        "sys.path[:0] = " + repr(search_path) + "\n"
        "import docs_server\n"
        "docs_server.run(" + repr(str(site)) + ", port=0)\n"
    )

    env = dict(os.environ)
    env.pop("PYTHONUNBUFFERED", None)

    proc = subprocess.Popen(
        [sys.executable, "-c", child_code],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        env=env,
        cwd=str(tmp_path),
    )

    result = {}

    def reader():
        try:
            result["line"] = proc.stdout.readline()
        except Exception as exc:  # pragma: no cover - diagnostic only
            result["error"] = exc

    try:
        t = threading.Thread(target=reader, daemon=True)
        t.start()
        t.join(5.0)
        still_running = proc.poll() is None
        assert not t.is_alive(), "no stdout line received within 5 seconds"
        assert "error" not in result, repr(result.get("error"))
        assert still_running, "child exited before/while printing the URL line"
        line = result["line"].decode("utf-8", errors="replace").rstrip("\r\n")
        match = re.fullmatch(r"Serving docs at http://127\.0\.0\.1:(\d+)/", line)
        assert match is not None, "unexpected first line: " + repr(line)
        port = int(match.group(1))
        assert 0 < port < 65536, "printed port must be the actually bound port, got " + repr(port)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        if proc.stdout is not None:
            proc.stdout.close()

    # Part 2: in-process run without open_browser; serve_forever raises KeyboardInterrupt.
    site2 = tmp_path / "site2"
    _write_site(site2)

    calls = []

    def record_open(*args, **kwargs):
        calls.append(("open", args, kwargs))
        return True

    def record_open_new(*args, **kwargs):
        calls.append(("open_new", args, kwargs))
        return True

    def record_open_new_tab(*args, **kwargs):
        calls.append(("open_new_tab", args, kwargs))
        return True

    def raising_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(webbrowser, "open", record_open)
    monkeypatch.setattr(webbrowser, "open_new", record_open_new)
    monkeypatch.setattr(webbrowser, "open_new_tab", record_open_new_tab)
    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", raising_serve_forever)
    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", raising_serve_forever, raising=False)

    try:
        docs_server.run(str(site2), port=0)
    except KeyboardInterrupt:
        pass

    assert calls == [], "webbrowser was called without open_browser: " + repr(calls)