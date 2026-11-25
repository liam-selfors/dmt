# hotdocs-criterion: sha256:1e98110b6f0feb61e544768354da45fe4e81020634470609672e311b499c3173
import json
import os
from pathlib import Path

import docs_task


def write_fake_docs_server(repo_root, log_path):
    d = Path(repo_root) / "gen" / "docs-server"
    d.mkdir(parents=True, exist_ok=True)
    src = (
        "import json\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def make_server(directory, *, host='127.0.0.1', port=8080):\n"
        "    import functools\n"
        "    import http.server\n"
        "    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=directory)\n"
        "    return http.server.ThreadingHTTPServer((host, port), handler)\n"
        "\n"
        "def run(directory, *, host='127.0.0.1', port=8080, open_browser=False):\n"
        "    rec = {'directory': str(directory), 'host': host, 'port': port, 'open_browser': open_browser}\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps(rec) + '\\n')\n"
        "    return None\n"
    )
    (d / "docs_server.py").write_text(src, encoding="utf-8")


def read_log(log_path):
    p = Path(log_path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_docs_serve_missing_then_serves_with_flags(tmp_path, capsys):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "run_calls.log"
    write_fake_docs_server(repo_root, log_path)

    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n", encoding="utf-8")
    (project / "models").mkdir()

    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: ':memory:'\n"
        "      schema: main\n",
        encoding="utf-8",
    )

    assert not (project / "target" / "docs").exists()

    # First: no docs yet.
    rc1 = docs_task.main(["docs", "serve", "--project-dir", str(project)], repo_root=str(repo_root))
    out1 = capsys.readouterr()
    assert rc1 == 3
    assert "no docs found: run dmt docs generate" in (out1.out + out1.err)
    assert read_log(log_path) == []

    # docs generate
    docs_task.main(
        ["docs", "generate", "--project-dir", str(project), "--profiles-dir", str(profiles)],
        repo_root=str(repo_root),
    )
    capsys.readouterr()
    docs_dir = project / "target" / "docs"
    index = docs_dir / "index.html"
    if not index.is_file():
        # Ensure the precondition of the serve behavior under test.
        docs_dir.mkdir(parents=True, exist_ok=True)
        index.write_text("<!DOCTYPE html><html><head><title>shop data model</title></head><body></body></html>", encoding="utf-8")

    rc2 = docs_task.main(
        ["docs", "serve", "--project-dir", str(project), "--port", "9001", "--open"],
        repo_root=str(repo_root),
    )
    capsys.readouterr()
    assert rc2 == 0

    calls = read_log(log_path)
    assert len(calls) == 1
    call = calls[0]
    assert call["port"] == 9001
    assert call["host"] == "127.0.0.1"
    assert call["open_browser"] is True
    assert os.path.realpath(call["directory"]) == os.path.realpath(str(docs_dir))