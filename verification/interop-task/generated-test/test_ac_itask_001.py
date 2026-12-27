# hotdocs-criterion: sha256:cdd89b8811aebb355b6fd8ea25d3d9f750383fe1b2d96004b0692fd6d1de0e2c
import pytest

import interop_task


DIR = object()


def _argv_cases():
    return [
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
        ["import", "warehouse", "--project-dir", DIR, "--schema", "main", "--out", "w", "--overw"],
        ["import", "ddl", "--project-dir", DIR, "--dialect", "postgres", "--out", "q",
         "--default-sch", "x", "a.sql"],
        ["dbt", "export", "--project-dir", DIR, "--out", "d", "--contr"],
        ["dbt", "lineage", "--project-dir", DIR, "--dbt-man", "m.json"],
    ]


CASES = _argv_cases()


def _ids():
    out = []
    for argv in CASES:
        out.append(" ".join("DIR" if a is DIR else a for a in argv) or "<empty>")
    return out


@pytest.fixture
def project(tmp_path, monkeypatch):
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(proj / "dev.duckdb")) + "\n"
        "      schema: main\n"
    )
    (proj / "a.sql").write_text("CREATE TABLE t (id integer);\n")
    (proj / "m.json").write_text("{}\n")
    monkeypatch.setenv("DMT_PROFILES_DIR", str(proj))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(proj)
    return proj


@pytest.mark.parametrize("argv_template", CASES, ids=_ids())
def test_usage_errors_return_3_with_usage_on_stderr(project, capsys, argv_template):
    argv = [str(project) if a is DIR else a for a in argv_template]
    result = interop_task.main(argv)
    captured = capsys.readouterr()
    assert result == 3
    assert "usage" in captured.err.lower()