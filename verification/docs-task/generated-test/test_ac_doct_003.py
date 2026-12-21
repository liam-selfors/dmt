# hotdocs-criterion: sha256:6cb43108cba5fa50e92460efd57282b2da58a9784d997943fc50e354ad5833ca
import json
from pathlib import Path

import docs_task


def _write_fake_docs_server(repo_root, log_path):
    slug_dir = Path(repo_root) / "gen" / "docs-server"
    slug_dir.mkdir(parents=True, exist_ok=True)
    source = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "\n"
        "def make_server(directory, *, host=" + repr("127.0.0.1") + ", port=8080):\n"
        "    import functools\n"
        "    import http.server\n"
        "    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=directory)\n"
        "    return http.server.ThreadingHTTPServer((host, port), handler)\n"
        "\n"
        "\n"
        "def run(directory, *, host=" + repr("127.0.0.1") + ", port=8080, open_browser=False):\n"
        "    record = " + repr({}) + "\n"
        "    record[" + repr("directory") + "] = str(directory)\n"
        "    record[" + repr("host") + "] = host\n"
        "    record[" + repr("port") + "] = port\n"
        "    record[" + repr("open_browser") + "] = open_browser\n"
        "    with open(LOG_PATH, " + repr("a") + ", encoding=" + repr("utf-8") + ") as fh:\n"
        "        fh.write(json.dumps(record) + " + repr("\n") + ")\n"
        "    return None\n"
    )
    (slug_dir / "docs_server.py").write_text(source, encoding="utf-8")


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
        "      schema: main\n"
        "      path: ':memory:'\n",
        encoding="utf-8",
    )


def _read_log(log_path):
    if not log_path.exists():
        return []
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [json.loads(l) for l in lines]


def test_docs_serve_without_docs_then_with_docs(tmp_path, capsys):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "run_calls.log"
    _write_fake_docs_server(repo_root, log_path)

    project_dir = tmp_path / "shop"
    _write_minimal_project(project_dir)
    assert not (project_dir / "target" / "docs").exists()

    # First: no docs generated yet.
    capsys.readouterr()
    rc1 = docs_task.main(
        ["docs", "serve", "--project-dir", str(project_dir)],
        repo_root=str(repo_root),
    )
    captured = capsys.readouterr()
    assert rc1 == 3
    assert "no docs found: run dmt docs generate" in (captured.out + captured.err)
    assert _read_log(log_path) == []

    # Generate docs.
    rc_gen = docs_task.main(
        ["docs", "generate", "--project-dir", str(project_dir)],
        repo_root=str(repo_root),
    )
    assert rc_gen == 0
    assert (project_dir / "target" / "docs" / "index.html").is_file()

    # Second: serve with port and --open.
    capsys.readouterr()
    rc2 = docs_task.main(
        [
            "docs", "serve", "--project-dir", str(project_dir),
            "--port", "9001", "--open",
        ],
        repo_root=str(repo_root),
    )
    assert rc2 == 0

    calls = _read_log(log_path)
    assert len(calls) == 1
    call = calls[0]
    assert call["port"] == 9001
    assert call["host"] == "127.0.0.1"
    assert call["open_browser"] is True