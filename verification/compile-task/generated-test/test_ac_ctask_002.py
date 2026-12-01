# hotdocs-criterion: sha256:ccf91496046276d8fe414a44fc843eb34125fea8e6e9b913490a69d75cec1a5d
import argparse
import os

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _isolate_env(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET", "DMT_LOG_FORMAT"):
        monkeypatch.delenv(name, raising=False)
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    monkeypatch.chdir(str(workdir))


def _write_minimal_project(project_dir):
    project_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models").mkdir()


def test_missing_profiles_returns_3_and_duckdb_context(tmp_path, monkeypatch, capsys):
    _isolate_env(monkeypatch, tmp_path)

    # First: minimal project with no profiles.yml anywhere.
    first = tmp_path / "first" / "shop"
    _write_minimal_project(first)

    code = compile_task.main(["compile", "--project-dir", str(first)])
    captured = capsys.readouterr()
    assert code == 3
    assert "profiles" in captured.err.lower()

    # Second: same project with a duckdb profile whose target schema is "main".
    second = tmp_path / "second" / "shop"
    _write_minimal_project(second)
    (second / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
        encoding="utf-8",
    )

    parser = argparse.ArgumentParser(prog="dmt")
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