# hotdocs-criterion: sha256:743afc3f7f52dea7773784b7263a2f16de18a95721d6098e4749834366c8b1a7
import json
import os

import docs_task


def _write_fake_docs_server(repo_root, log_path):
    slug_dir = os.path.join(repo_root, "gen", "docs-server")
    os.makedirs(slug_dir, exist_ok=True)
    source = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "\n"
        "def make_server(directory, *, host=" + repr("127.0.0.1") + ", port=8080):\n"
        "    raise RuntimeError(" + repr("make_server is not expected in this test") + ")\n"
        "\n"
        "\n"
        "def run(directory, *, host=" + repr("127.0.0.1") + ", port=8080, open_browser=False):\n"
        "    record = {" + repr("directory") + ": str(directory), "
        + repr("host") + ": host, "
        + repr("port") + ": port, "
        + repr("open_browser") + ": open_browser}\n"
        "    with open(LOG_PATH, " + repr("a") + ", encoding=" + repr("utf-8") + ") as fh:\n"
        "        fh.write(json.dumps(record) + " + repr("\n") + ")\n"
        "    return None\n"
    )
    with open(os.path.join(slug_dir, "docs_server.py"), "w", encoding="utf-8") as fh:
        fh.write(source)


def _read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def test_ac_doct_003_serve_without_docs_then_with_docs(tmp_path, capsys, monkeypatch):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "run_calls.log"
    _write_fake_docs_server(str(repo_root), str(log_path))

    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    assert not (project / "target" / "docs").exists()

    monkeypatch.chdir(tmp_path)
    capsys.readouterr()

    # First: no target/docs -> exit 3 with the message, run never called.
    rc = docs_task.main(
        ["docs", "serve", "--project-dir", str(project)], repo_root=str(repo_root)
    )
    out = capsys.readouterr()
    assert rc == 3
    assert "no docs found: run dmt docs generate" in (out.out + out.err)
    assert _read_log(str(log_path)) == []

    # The site docs generate produces: target/docs/index.html.
    docs_dir = project / "target" / "docs"
    docs_dir.mkdir(parents=True)
    (docs_dir / "index.html").write_text(
        "<!DOCTYPE html><html><head><title>shop data model</title></head><body></body></html>\n",
        encoding="utf-8",
    )

    # Second: serves with port 9001, default host, open_browser True.
    rc2 = docs_task.main(
        ["docs", "serve", "--project-dir", str(project), "--port", "9001", "--open"],
        repo_root=str(repo_root),
    )
    capsys.readouterr()
    calls = _read_log(str(log_path))
    assert len(calls) == 1, calls
    call = calls[0]
    assert call["port"] == 9001
    assert call["host"] == "127.0.0.1"
    assert call["open_browser"] is True
    assert rc2 == 0