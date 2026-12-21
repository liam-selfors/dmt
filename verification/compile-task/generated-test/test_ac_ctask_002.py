# hotdocs-criterion: sha256:480625b3bb7e3def8eadedfd1ca8b076c3337d88e2596301a62f52e15c5a7888
import argparse
import os

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_minimal_project(project_dir, name):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n", encoding="utf-8"
    )


def _isolate_env(monkeypatch, tmp_path):
    home = tmp_path / "empty_home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for var in ("DMT_PROFILES_DIR", "DMT_TARGET", "DMT_LOG_FORMAT"):
        monkeypatch.delenv(var, raising=False)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)


def test_missing_profiles_returns_3_and_mentions_profiles(tmp_path, monkeypatch, capsys):
    _isolate_env(monkeypatch, tmp_path)
    project_dir = tmp_path / "shop_no_profiles"
    _write_minimal_project(project_dir, "shop")

    rc = compile_task.main(["compile", "--project-dir", str(project_dir)])

    captured = capsys.readouterr()
    assert rc == 3
    assert "profiles" in captured.err.lower()


def test_build_context_fills_defaults_and_dialect_from_duckdb_target(tmp_path, monkeypatch):
    _isolate_env(monkeypatch, tmp_path)
    project_dir = tmp_path / "shop_with_profile"
    _write_minimal_project(project_dir, "shop")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
        encoding="utf-8",
    )
    (project_dir / "target").mkdir()

    parser = argparse.ArgumentParser()
    compile_task.add_common_arguments(parser)
    args = parser.parse_args(["--project-dir", str(project_dir)])

    ctx = compile_task.build_context(args)

    project = field(ctx, "project")
    defaults = field(project, "defaults")
    assert field(defaults, "schema") == "main"
    assert field(defaults, "audit_schema") == "main"

    dialect = field(ctx, "dialect")
    assert dialect is not None
    assert field(dialect, "name") == "duckdb"