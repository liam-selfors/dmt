# hotdocs-criterion: sha256:e2af9e89c6d6dcf570e7af890b0d1c2f86bd4b2aa7627e4e787c1ad21a2b6e56
import os

import pytest

import docs_task


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n"
    )
    (project / "profiles.yml").write_text(profiles)
    home = tmp_path / "home"
    for sub in (".dmt", ".dbt"):
        d = home / sub
        d.mkdir(parents=True)
        (d / "profiles.yml").write_text(profiles)
    return project, home


def test_ac_doct_001_usage_and_config_errors_return_3(tmp_path, monkeypatch, capsys):
    project, home = _make_project(tmp_path)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(str(project))
    d = str(project)

    # First case: unknown target; stderr mentions it.
    rc = docs_task.main(["docs", "generate", "--project-dir", d, "--target", "nope"])
    captured = capsys.readouterr()
    assert rc == 3
    assert "nope" in captured.err

    cases = [
        [],
        ["erd"],
        ["docs"],
        ["erd", "export", "--project-dir", d],
        ["erd", "export", "--project-dir", d, "--format", "mermaid", "-s", "colour:red"],
        ["docs", "publish"],
        ["erd", "export", "--project-dir", d, "--format", "png"],
        ["docs", "serve", "--project-dir", d, "--port", "x"],
        ["docs", "generate", "--project-dir", d, "--with-pl"],
        ["docs", "serve", "--project-dir", d, "--po", "1"],
        ["erd", "export", "--project-dir", d, "--form", "dot"],
        ["erd", "export", "--project-dir", d, "--format"],
    ]
    for argv in cases:
        rc = docs_task.main(list(argv))
        capsys.readouterr()
        assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)