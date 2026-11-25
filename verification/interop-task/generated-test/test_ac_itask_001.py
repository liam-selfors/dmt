# hotdocs-criterion: sha256:ab4da1039d04b8f1e68bb8bad917366e2ee278eac5d87a5eed08ff022b7e31c8
import os

import pytest

import interop_task


def _make_project(root):
    proj = os.path.join(root, "shop")
    os.makedirs(proj, exist_ok=True)
    with open(os.path.join(proj, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\n" + "config-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(os.path.join(root, "dev.duckdb")) + "\n"
    )
    with open(os.path.join(proj, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    return proj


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


CASE_COUNT = 15


@pytest.mark.parametrize("index", list(range(CASE_COUNT)))
def test_usage_errors_return_3(tmp_path, monkeypatch, capsys, index):
    root = str(tmp_path)
    proj = _make_project(root)
    monkeypatch.chdir(root)
    monkeypatch.setenv("DMT_PROFILES_DIR", proj)
    for base in (root, proj):
        with open(os.path.join(base, "a.sql"), "w") as fh:
            fh.write("create table t (id integer primary key);\n")
        with open(os.path.join(base, "m.json"), "w") as fh:
            fh.write('{"metadata": {}, "nodes": {}, "sources": {}}\n')

    argv = _argv_cases(proj)[index]
    capsys.readouterr()
    try:
        rc = interop_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - main must not exit
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    captured = capsys.readouterr()
    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)
    assert "usage" in captured.err.lower(), (
        "no usage message on stderr for " + repr(argv) + ": " + repr(captured.err)
    )