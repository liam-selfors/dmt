# hotdocs-criterion: sha256:217fe214de1cc632eedcce67d3bcb21acef6383808a52635dea2717e751e1863
"""AC-ITASK-001: usage errors in `interop_task.main` return 3 with a usage message on stderr."""

import pytest

import interop_task


DIR = "<DIR>"

CASES = [
    ["import"],
    ["import", "warehouse", "--project-dir", DIR, "--out", "m"],
    ["import", "ddl", "--project-dir", DIR, "--dialect", "mysql", "--out", "m", "a.sql"],
    ["dbt", "export", "--project-dir", DIR],
    ["dbt", "fly"],
    [],
    ["dbt"],
    ["import", "warehouse", "--project-dir", DIR, "--schema", "main"],
    ["import", "ddl", "--project-dir", DIR, "--out", "x", "a.sql"],
    ["import", "ddl", "--project-dir", DIR, "--dialect", "postgres", "a.sql"],
    ["dbt", "lineage", "--project-dir", DIR],
    # abbreviated flags are not accepted
    ["import", "warehouse", "--project-dir", DIR, "--schema", "main", "--out", "w", "--overw"],
    ["import", "ddl", "--project-dir", DIR, "--dialect", "postgres", "--out", "q",
     "--default-sch", "x", "a.sql"],
    ["dbt", "export", "--project-dir", DIR, "--out", "d", "--contr"],
    ["dbt", "lineage", "--project-dir", DIR, "--dbt-man", "m.json"],
]


def _make_project(root):
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr("dev.duckdb") + "\n"
        "      schema: main\n"
    )
    (root / "profiles.yml").write_text(profiles)
    (root / "a.sql").write_text("CREATE TABLE t (id integer);\n")
    (root / "m.json").write_text("{}")


@pytest.mark.parametrize("argv", CASES, ids=[" ".join(c) or "<empty>" for c in CASES])
def test_usage_errors_return_3_with_usage_on_stderr(argv, tmp_path, monkeypatch, capsys):
    project = tmp_path / "shop"
    project.mkdir()
    _make_project(project)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)

    real_argv = [str(project) if a == DIR else a for a in argv]
    capsys.readouterr()

    rc = interop_task.main(real_argv)

    captured = capsys.readouterr()
    assert rc == 3, "argv=" + repr(real_argv) + " stderr=" + repr(captured.err)
    assert "usage" in captured.err.lower(), (
        "argv=" + repr(real_argv) + " stderr=" + repr(captured.err)
    )