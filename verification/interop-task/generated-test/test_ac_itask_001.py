# hotdocs-criterion: sha256:34bd37bc4fcd55cf1529b865e35a69217241499044a32e6f98479f5056ffb9ff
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
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )
    return project


def _write_inputs(directory):
    (directory / "a.sql").write_text("create table t (id integer primary key);\n")
    (directory / "m.json").write_text('{"metadata": {}, "nodes": {}, "sources": {}}\n')


def _cases(d):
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
def test_usage_errors_return_3_with_usage_on_stderr(tmp_path, monkeypatch, capsys, index):
    project = _make_project(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    _write_inputs(work)
    _write_inputs(project)
    monkeypatch.chdir(work)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    argv = _cases(str(project))[index]
    capsys.readouterr()
    try:
        rc = interop_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main let SystemExit escape for " + repr(argv) + ": " + repr(exc.code))
    captured = capsys.readouterr()

    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc) + "; stderr: " + repr(captured.err)
    assert "usage" in captured.err.lower(), (
        "argv " + repr(argv) + " printed no usage message on stderr: " + repr(captured.err)
    )
    # Nothing should have been written by a refused invocation.
    for name in ("m", "w", "q", "x", "d"):
        assert not (project / name).exists(), "argv " + repr(argv) + " created " + repr(name)