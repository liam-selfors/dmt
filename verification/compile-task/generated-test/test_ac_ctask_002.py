# hotdocs-criterion: sha256:8f977821abc0d2fc6b593f4720a9718c5d7d9cd78f79516c6930a0c2bba89dea
import argparse
import os

import pytest

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_minimal_project(path, name):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write("name: " + name + "\n" + "config-version: 1\n")


def _isolate_env(monkeypatch, tmp_path):
    home = tmp_path / "empty_home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for var in ("DMT_PROFILES_DIR", "DMT_TARGET", "DMT_LOG_FORMAT"):
        monkeypatch.delenv(var, raising=False)
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(str(work))
    return home


def test_missing_profiles_returns_3_and_duckdb_context(tmp_path, monkeypatch, capsys):
    _isolate_env(monkeypatch, tmp_path)

    # First project: no profiles.yml anywhere.
    proj1 = tmp_path / "proj1"
    _write_minimal_project(str(proj1), "shop")
    assert not (proj1 / "profiles.yml").exists()

    rc = compile_task.main(["compile", "--project-dir", str(proj1)])
    captured = capsys.readouterr()
    assert rc == 3
    assert "profiles" in captured.err.lower()

    # Second project: same project, with a duckdb profile whose schema is "main".
    proj2 = tmp_path / "proj2"
    _write_minimal_project(str(proj2), "shop")
    profiles_text = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )
    with open(str(proj2 / "profiles.yml"), "w", encoding="utf-8") as fh:
        fh.write(profiles_text)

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