import os
import re
import socketserver
import subprocess
import sys
import threading
import http.server
import webbrowser

import docs_server


def _module_search_dir():
    path = os.path.abspath(docs_server.__file__)
    if os.path.basename(path) == "__init__.py":
        return os.path.dirname(os.path.dirname(path))
    return os.path.dirname(path)


def _make_docs_dir(tmp_path):
    d = tmp_path / "site"
    d.mkdir()
    (d / "index.html").write_text("<html><body>docs</body></html>", encoding="utf-8")
    return d


def test_run_prints_bound_url_flushed_and_does_not_open_browser(tmp_path, monkeypatch):
    docs_dir = _make_docs_dir(tmp_path)

    # Part 1: child process with stdout piped (not a terminal).
    env = dict(os.environ)
    env.pop("PYTHONUNBUFFERED", None)
    search = _module_search_dir()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = search + (os.pathsep + existing if existing else "")
    code = (
        "import sys\n"
        "import docs_server\n"
        "docs_server.run(sys.argv[1], port=0)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code, str(docs_dir)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        cwd=str(tmp_path),
        env=env,
    )
    result = {}

    def reader():
        try:
            result["line"] = proc.stdout.readline()
        except Exception as exc:  # pragma: no cover
            result["error"] = exc

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        t.join(timeout=5)
        still_running = proc.poll() is None
        assert not t.is_alive(), "no stdout line received within 5 seconds"
        line = result.get("line", b"").decode("utf-8", "replace").strip()
        assert still_running, (
            "child exited before line was read; stderr: "
            + (proc.stderr.read().decode("utf-8", "replace") if proc.poll() is not None else "")
        )
        m = re.fullmatch(r"Serving docs at http://127\.0\.0\.1:(\d+)/", line)
        assert m, "unexpected first stdout line: %r" % line
        assert int(m.group(1)) > 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        for stream in (proc.stdout, proc.stderr):
            try:
                stream.close()
            except Exception:
                pass

    # Part 2: in-process run without open_browser; serve_forever raises KeyboardInterrupt.
    calls = []

    def fake_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt()

    def record(*args, **kwargs):
        calls.append((args, kwargs))
        return True

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", fake_serve_forever)
    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", fake_serve_forever, raising=False)
    monkeypatch.setattr(webbrowser, "open", record)
    monkeypatch.setattr(webbrowser, "open_new", record)
    monkeypatch.setattr(webbrowser, "open_new_tab", record)

    try:
        docs_server.run(str(docs_dir), port=0)
    except KeyboardInterrupt:
        pass

    assert calls == [], "webbrowser.open was called without open_browser: %r" % calls