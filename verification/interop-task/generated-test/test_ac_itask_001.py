# hotdocs-criterion: sha256:51b348e9a4452051adf5cc6eb3464d8cb1a870dc4dd344eaa87b4d75531c706d
"""AC-ITASK-001: usage errors make interop_task.main return 3 with usage on stderr."""

import pytest

import interop_task


DIR = object()  # placeholder replaced by the project directory


CASES = [
    ("import-only", ["import"]),
    ("warehouse-missing-schema",
     ["import", "warehouse", "--project-dir", DIR, "--out", "m"]),
    ("ddl-unknown-dialect",
     ["import", "ddl", "--project-dir", DIR, "--dialect", "mysql", "--out", "m", "a.sql"]),
    ("export-missing-out", ["dbt", "export", "--project-dir", DIR]),
    ("dbt-unknown-subcommand", ["dbt", "fly"]),
    ("empty-argv", []),
    ("dbt-only", ["dbt"]),
    ("warehouse-missing-out",
     ["import", "warehouse", "--project-dir", DIR, "--schema", "main"]),
    ("ddl-missing-dialect",
     ["import", "ddl", "--project-dir", DIR, "--out", "x", "a.sql"]),
    ("ddl-missing-out",
     ["import", "ddl", "--project-dir", DIR, "--dialect", "postgres", "a.sql"]),
    ("lineage-missing-manifest", ["dbt", "lineage", "--project-dir", DIR]),
    ("abbrev-overwrite",
     ["import", "warehouse", "--project-dir", DIR, "--schema", "main",
      "--out", "w", "--overw"]),
    ("abbrev-default-schema",
     ["import", "ddl", "--project-dir", DIR, "--dialect", "postgres",
      "--out", "q", "--default-sch", "x", "a.sql"]),
    ("abbrev-contracts",
     ["dbt", "export", "--project-dir", DIR, "--out", "d", "--contr"]),
    ("abbrev-dbt-manifest",
     ["dbt", "lineage", "--project-dir", DIR, "--dbt-man", "m.json"]),
]


@pytest.fixture
def project(tmp_path, monkeypatch):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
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
    (project_dir / "a.sql").write_text(
        "CREATE TABLE t (id INTEGER PRIMARY KEY);\n", encoding="utf-8"
    )
    (project_dir / "m.json").write_text(
        '{"metadata": {"project_name": "analytics"}, "nodes": {}, "sources": {}}\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project_dir))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project_dir)
    return project_dir


@pytest.mark.parametrize("argv_template", [c[1] for c in CASES], ids=[c[0] for c in CASES])
def test_usage_errors_return_3_with_usage_on_stderr(project, capsys, argv_template):
    argv = [str(project) if a is DIR else a for a in argv_template]

    rc = interop_task.main(argv)

    captured = capsys.readouterr()
    assert rc == 3, (argv, rc, captured.err)
    assert "usage" in captured.err.lower(), (argv, captured.err)