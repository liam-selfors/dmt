# hotdocs-criterion: sha256:af5b860f6d2a1fa3b6a8c51701f4787435bbcb76b5c118f7e3120e7cce614cd2
import os

import pytest

import interop_task


DIR = object()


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
    ["import", "warehouse", "--project-dir", DIR, "--schema", "main", "--out", "w", "--overw"],
    ["import", "ddl", "--project-dir", DIR, "--dialect", "postgres", "--out", "q",
     "--default-sch", "x", "a.sql"],
    ["dbt", "export", "--project-dir", DIR, "--out", "d", "--contr"],
    ["dbt", "lineage", "--project-dir", DIR, "--dbt-man", "m.json"],
]


def _make_project(root):
    project = os.path.join(root, "shop")
    os.makedirs(project)
    with open(os.path.join(project, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      schema: main\n"
            "      path: dev.duckdb\n"
        )
    return project


@pytest.mark.parametrize("template", CASES, ids=[str(i) for i in range(len(CASES))])
def test_usage_errors_return_3(template, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    root = str(tmp_path)
    project = _make_project(root)
    for base in (root, project):
        with open(os.path.join(base, "a.sql"), "w") as fh:
            fh.write("create table t (id integer primary key);\n")
        with open(os.path.join(base, "m.json"), "w") as fh:
            fh.write("{}\n")
    monkeypatch.chdir(root)

    argv = [project if part is DIR else part for part in template]
    capsys.readouterr()
    try:
        rc = interop_task.main(argv)
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    captured = capsys.readouterr()
    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc) + "; stderr: " + captured.err
    assert "usage" in captured.err.lower(), (
        "argv " + repr(argv) + " printed no usage on stderr: " + repr(captured.err)
    )