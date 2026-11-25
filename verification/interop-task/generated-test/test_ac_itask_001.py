# hotdocs-criterion: sha256:6380d01786b269015fd672a61199dbdbbfabf537a5600805f5f0453278f7edf0
import os

import pytest

import interop_task


def _make_project(base):
    project = base / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: dev.duckdb\n"
        "      schema: main\n"
    )
    (project / "a.sql").write_text("create table t (id integer);\n")
    (project / "m.json").write_text("{}\n")
    return project


def _argv_cases(d):
    return [
        ["import"],
        ["import", "warehouse", "--project-dir", d, "--out", "m"],
        ["import", "ddl", "--project-dir", d, "--dialect", "mysql", "--out", "m", "a.sql"],
        ["dbt", "export", "--project-dir", d],
        ["dbt", "fly"],
        [],
        ["dbt"],
        ["import", "warehouse", "--project-dir", d, "--schema", "main"],
        ["import", "ddl", "--project-dir", d, "--out", "x", "a.sql"],
        ["import", "ddl", "--project-dir", d, "--dialect", "postgres", "a.sql"],
        ["dbt", "lineage", "--project-dir", d],
        ["import", "warehouse", "--project-dir", d, "--schema", "main", "--out", "w", "--overw"],
        ["import", "ddl", "--project-dir", d, "--dialect", "postgres", "--out", "q",
         "--default-sch", "x", "a.sql"],
        ["dbt", "export", "--project-dir", d, "--out", "d", "--contr"],
        ["dbt", "lineage", "--project-dir", d, "--dbt-man", "m.json"],
    ]


@pytest.mark.parametrize("index", list(range(15)))
def test_usage_errors_return_3_with_usage_on_stderr(index, tmp_path, monkeypatch, capsys):
    project = _make_project(tmp_path)
    monkeypatch.chdir(project)
    monkeypatch.setenv("DBT_PROFILES_DIR", str(project))
    argv = _argv_cases(str(project))[index]

    capsys.readouterr()
    try:
        rc = interop_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - main must not exit
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    captured = capsys.readouterr()

    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc) + "; stderr=" + repr(captured.err)
    assert "usage" in captured.err.lower(), (
        "argv " + repr(argv) + " printed no usage on stderr: " + repr(captured.err)
    )
    # nothing should have been written for usage errors
    for out_name in ("m", "w", "x", "q", "d"):
        assert not os.path.isdir(os.path.join(str(project), out_name)), (
            "argv " + repr(argv) + " created output directory " + repr(out_name)
        )