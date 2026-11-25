# hotdocs-criterion: sha256:c88b05cd2fc06c165fc9edd7d2b7324af7bd7ca81b3eb5329ccb4762382353ef
import argparse
import os

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _clean_env(monkeypatch, home):
    for key in list(os.environ):
        if key.startswith("DMT_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("USERPROFILE", raising=False)


def _minimal_project(path, name):
    path.mkdir(parents=True, exist_ok=True)
    (path / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )
    return path


def test_missing_profiles_returns_3_and_duckdb_context(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    _clean_env(monkeypatch, home)
    monkeypatch.chdir(work)

    # First: no profiles.yml anywhere
    proj1 = _minimal_project(tmp_path / "proj1", "shop")
    rc = compile_task.main(["compile", "--project-dir", str(proj1)])
    captured = capsys.readouterr()
    assert rc == 3
    assert "profiles" in captured.err.lower()

    # Second: same project with a duckdb profile whose target schema is "main"
    proj2 = _minimal_project(tmp_path / "proj2", "shop")
    (proj2 / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
        encoding="utf-8",
    )

    parser = argparse.ArgumentParser()
    compile_task.add_common_arguments(parser)
    args = parser.parse_args(["--project-dir", str(proj2)])
    ctx = compile_task.build_context(args)

    project = field(ctx, "project")
    defaults = field(project, "defaults")
    assert field(defaults, "schema") == "main"
    assert field(defaults, "audit_schema") == "main"

    dialect = field(ctx, "dialect")
    assert dialect is not None
    assert field(dialect, "name") == "duckdb"