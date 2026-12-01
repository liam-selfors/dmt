# hotdocs-criterion: sha256:bb831de53ef5b877d8228af330b65f13a260eca1af98c0264d1cb3c1e289657c
import re

import pytest

import interop_task


PROJECT_DIR_HELP = "Directory holding dmt_project.yml (default: the current directory)"

OVERWRITE_HELP = "Replace files that already exist"

SUBCOMMAND_HELPS = {
    ("import", "warehouse"): [
        PROJECT_DIR_HELP,
        "Schema to import (repeatable)",
        "Directory for the model files, relative to the project directory",
        OVERWRITE_HELP,
        "Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)",
        "Leave constraint names out of the model files",
    ],
    ("import", "ddl"): [
        PROJECT_DIR_HELP,
        "Directory for the model files, relative to the project directory",
        OVERWRITE_HELP,
        "SQL dialect of the files, as an adapter type",
        "Schema for tables that name none (default: public)",
        "DDL file to import (one or more)",
    ],
    ("dbt", "export"): [
        PROJECT_DIR_HELP,
        "Directory for the dbt YAML files",
        "Also write model contracts with enforced column types and constraints",
        "Use only dbt's builtin tests, never dbt_utils tests",
        OVERWRITE_HELP,
    ],
    ("dbt", "lineage"): [
        PROJECT_DIR_HELP,
        "The dbt manifest.json to read",
    ],
}


def normalize(text):
    return re.sub(r"\s+", " ", text)


def run_main(argv, capsys):
    capsys.readouterr()
    try:
        rc = interop_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    out = capsys.readouterr().out
    return rc, out


@pytest.fixture(autouse=True)
def wide_columns(monkeypatch, tmp_path):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("argv", [["import", "--help"], ["dbt", "--help"]])
def test_verb_help_returns_zero(argv, capsys):
    rc, out = run_main(argv, capsys)
    assert rc == 0, "expected 0 for " + repr(argv) + ", got " + repr(rc)
    assert rc != 3


@pytest.mark.parametrize(
    "argv",
    [
        ["import", "warehouse", "--help"],
        ["import", "ddl", "--help"],
        ["dbt", "export", "--help"],
        ["dbt", "lineage", "--help"],
        ["dbt", "export", "-h"],
    ],
)
def test_subcommand_help_contains_table_texts(argv, capsys):
    rc, out = run_main(argv, capsys)
    assert rc == 0, "expected 0 for " + repr(argv) + ", got " + repr(rc)
    assert rc != 3
    flat = normalize(out)
    for text in SUBCOMMAND_HELPS[(argv[0], argv[1])]:
        assert normalize(text) in flat, (
            "help text " + repr(text) + " missing from stdout of " + repr(argv) + ":\n" + out
        )