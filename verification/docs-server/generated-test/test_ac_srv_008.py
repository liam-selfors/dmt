# hotdocs-criterion: sha256:f8dad19b565cde847de23d4e86a00f7965627da6ec6865bef4e7df8420d7e657
import os
import queue
import re
import socketserver
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import docs_server


def _module_import_root():
    module_file = Path(docs_server.__file__).resolve()
    if module_file.name == "__init__.py":
        return module_file.parent.parent
    return module_file.parent


def _make_site(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(
        "<!doctype html><html><body>hello docs</body></html>", encoding="utf-8"
    )
    return site


def test_run_prints_bound_url_flushed_while_serving(tmp_path):
    site = _make_site(tmp_path)
    import_root = str(_module_import_root())

    child_code = (
        "import sys\n"
        "sys.path.insert(0, " + repr(import_root) + ")\n"
        "import docs_server\n"
        "docs_server.run(" + repr(str(site)) + ", port=0)\n"
    )

    env = dict(os.environ)
    # The child's own run() must flush; do not let the environment do it.
    env.pop("PYTHONUNBUFFERED", None)

    stderr_path = tmp_path / "child_stderr.txt"
    with open(stderr_path, "wb") as stderr_file:
        proc = subprocess.Popen(
            [sys.executable, "-c", child_code],
            stdout=subprocess.PIPE,
            stderr=stderr_file,
            stdin=subprocess.DEVNULL,
            cwd=str(tmp_path),
            env=env,
        )
        try:
            lines = queue.Queue()

            def reader():
                try:
                    lines.put(proc.stdout.readline())
                except Exception as exc:  # pragma: no cover
                    lines.put(exc)

            t = threading.Thread(target=reader, daemon=True)
            t.start()
            try:
                raw = lines.get(timeout=5)
            except queue.Empty:
                raw = None

            still_running = proc.poll() is None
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

    stderr_text = stderr_path.read_text(encoding="utf-8", errors="replace")
    assert raw is not None, (
        "no stdout line within 5 seconds while serving; stderr:\n" + stderr_text
    )
    assert not isinstance(raw, Exception), repr(raw)
    assert still_running, (
        "child exited instead of serving; stderr:\n" + stderr_text
    )

    line = raw.decode("utf-8", errors="replace").strip()
    match = re.fullmatch(r"Serving docs at http://127\.0\.0\.1:(\d+)/", line)
    assert match is not None, "unexpected first stdout line: " + repr(line)
    port = int(match.group(1))
    assert 0 < port < 65536


def test_run_without_open_browser_does_not_open_browser(tmp_path, monkeypatch):
    site = _make_site(tmp_path)

    def fake_serve_forever(self, *args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", fake_serve_forever)

    opened = []

    def fake_open(*args, **kwargs):
        opened.append(("open", args, kwargs))
        return True

    def fake_open_new(*args, **kwargs):
        opened.append(("open_new", args, kwargs))
        return True

    def fake_open_new_tab(*args, **kwargs):
        opened.append(("open_new_tab", args, kwargs))
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    monkeypatch.setattr(webbrowser, "open_new", fake_open_new)
    monkeypatch.setattr(webbrowser, "open_new_tab", fake_open_new_tab)

    try:
        docs_server.run(str(site), port=0)
    except KeyboardInterrupt:
        raise AssertionError("run() let KeyboardInterrupt escape instead of ending cleanly")

    assert opened == []