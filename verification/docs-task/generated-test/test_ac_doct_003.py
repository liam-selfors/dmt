# hotdocs-criterion: sha256:d308ac15a54c1d74118cba1858ed53a90bcf70f1cc533a0c27515282802dab65
import json
import os
from pathlib import Path

import docs_task


def _write_fake_docs_server(repo_root, log_path):
    d = Path(repo_root) / "gen" / "docs-server"
    d.mkdir(parents=True, exist_ok=True)
    src = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "\n"
        "def make_server(directory, *, host='127.0.0.1', port=8080):\n"
        "    raise RuntimeError('make_server must not be called in this test')\n"
        "\n"
        "\n"
        "def run(directory, *, host='127.0.0.1', port=8080, open_browser=False):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps({'directory': str(directory), 'host': host,\n"
        "                             'port': port, 'open_browser': open_browser}) + '\\n')\n"
        "    return None\n"
    )
    (d / "docs_server.py").write_text(src, encoding="utf-8")


def _write_minimal_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models").mkdir(exist_ok=True)
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: dev.duckdb\n"
        "      schema: main\n",
        encoding="utf-8",
    )


def _read_log(log_path):
    if not log_path.exists():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_docs_serve_without_docs_then_with_port_and_open(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "docs_server_calls.log"
    _write_fake_docs_server(repo_root, log_path)

    project_dir = tmp_path / "shop"
    _write_minimal_project(project_dir)
    monkeypatch.chdir(project_dir)
    proj = str(project_dir)

    assert not (project_dir / "target" / "docs").exists()

    # First: no docs generated yet.
    capsys.readouterr()
    rc1 = docs_task.main(["docs", "serve", "--project-dir", proj], repo_root=str(repo_root))
    out1 = capsys.readouterr()
    assert rc1 == 3
    assert "no docs found: run dmt docs generate" in (out1.out + out1.err)
    assert _read_log(log_path) == []

    # Generate the docs.
    rc_gen = docs_task.main(["docs", "generate", "--project-dir", proj], repo_root=str(repo_root))
    capsys.readouterr()
    assert rc_gen == 0
    assert (project_dir / "target" / "docs" / "index.html").is_file()

    # Second: serve with --port 9001 --open.
    rc2 = docs_task.main(
        ["docs", "serve", "--project-dir", proj, "--port", "9001", "--open"],
        repo_root=str(repo_root),
    )
    assert rc2 == 0

    calls = _read_log(log_path)
    assert len(calls) == 1
    call = calls[0]
    assert call["port"] == 9001
    assert call["host"] == "127.0.0.1"
    assert call["open_browser"] is True
    assert os.path.realpath(call["directory"]) == os.path.realpath(
        str(project_dir / "target" / "docs")
    )