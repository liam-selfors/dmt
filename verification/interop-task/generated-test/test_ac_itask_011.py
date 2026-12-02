# hotdocs-criterion: sha256:05e9a16cbcca545c2eaf0830197151bd30182d621a6ae5f4c37e58356f359f8e
import re

import pytest

import interop_task


PROJECT_DIR_HELP = "Directory holding dmt_project.yml (default: the current directory)"

OVERWRITE_HELP = "Replace files that already exist"

WAREHOUSE_HELPS = [
    PROJECT_DIR_HELP,
    "Schema to import (repeatable)",
    "Directory for the model files, relative to the project directory",
    OVERWRITE_HELP,
    "Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)",
    "Leave constraint names out of the model files",
]

DDL_HELPS = [
    PROJECT_DIR_HELP,
    "Directory for the model files, relative to the project directory",
    OVERWRITE_HELP,
    "SQL dialect of the files, as an adapter type",
    "Schema for tables that name none (default: public)",
    "DDL file to import (one or more)",
]

EXPORT_HELPS = [
    PROJECT_DIR_HELP,
    "Directory for the dbt YAML files",
    "Also write model contracts with enforced column types and constraints",
    "Use only dbt's builtin tests, never dbt_utils tests",
    OVERWRITE_HELP,
    "Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write",
]

LINEAGE_HELPS = [
    PROJECT_DIR_HELP,
    "The dbt manifest.json to read",
]


def normalize(text):
    return re.sub(r"\s+", " ", text)


def run_main(argv, capsys):
    capsys.readouterr()
    try:
        rc = interop_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    captured = capsys.readouterr()
    return rc, captured.out


@pytest.mark.parametrize("argv", [["import", "--help"], ["dbt", "--help"]])
def test_verb_help_returns_zero(argv, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")
    rc, out = run_main(argv, capsys)
    assert rc == 0, "expected 0 for " + repr(argv) + ", got " + repr(rc)
    assert rc != 3


@pytest.mark.parametrize(
    "argv, helps",
    [
        (["import", "warehouse", "--help"], WAREHOUSE_HELPS),
        (["import", "ddl", "--help"], DDL_HELPS),
        (["dbt", "export", "--help"], EXPORT_HELPS),
        (["dbt", "lineage", "--help"], LINEAGE_HELPS),
        (["dbt", "export", "-h"], EXPORT_HELPS),
    ],
)
def test_subcommand_help_prints_help_texts(argv, helps, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")
    rc, out = run_main(argv, capsys)
    assert rc == 0, "expected 0 for " + repr(argv) + ", got " + repr(rc)
    assert rc != 3
    flat = normalize(out)
    for text in helps:
        assert normalize(text) in flat, (
            "help text " + repr(text) + " missing from stdout of " + repr(argv) + ":\n" + out
        )