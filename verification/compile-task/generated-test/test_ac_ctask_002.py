# hotdocs-criterion: sha256:8f977821abc0d2fc6b593f4720a9718c5d7d9cd78f79516c6930a0c2bba89dea
import argparse
import os

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_minimal_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )


def _isolate_env(monkeypatch, home):
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET", "DMT_LOG_FORMAT"):
        monkeypatch.delenv(name, raising=False)


def test_missing_profiles_returns_3_and_duckdb_context(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    _isolate_env(monkeypatch, home)

    # First: a minimal project with no profiles.yml anywhere.
    first = tmp_path / "first" / "shop"
    _write_minimal_project(first)
    monkeypatch.chdir(tmp_path)

    rc = compile_task.main(["compile", "--project-dir", str(first)])
    captured = capsys.readouterr()
    assert rc == 3
    assert "profiles" in captured.err.lower()

    # Second: the same project with a duckdb profile whose target schema is "main".
    second = tmp_path / "second" / "shop"
    _write_minimal_project(second)
    db_path = str(second / "dev.duckdb")
    profiles_text = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: "
        + repr(db_path)
        + "\n"
    )
    (second / "profiles.yml").write_text(profiles_text, encoding="utf-8")

    parser = argparse.ArgumentParser()
    compile_task.add_common_arguments(parser)
    args = parser.parse_args(["--project-dir", str(second)])

    ctx = compile_task.build_context(args)

    project = field(ctx, "project")
    defaults = field(project, "defaults")
    assert field(defaults, "schema") == "main"
    assert field(defaults, "audit_schema") == "main"

    dialect = field(ctx, "dialect")
    assert dialect is not None
    assert field(dialect, "name") == "duckdb"

    assert os.path.isabs(field(ctx, "project_dir"))