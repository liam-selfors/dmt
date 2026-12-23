# hotdocs-criterion: sha256:3526794fea4995f19a918ebf269cb62469d12a3999f3919b9dac39a686107cc8
"""AC-ITASK-011: -h/--help after each verb and subcommand prints the Help
table's text to stdout and makes main return 0 (never 3)."""

import re

import pytest

import interop_task


PROJECT_DIR_HELP = "Directory holding dmt_project.yml (default: the current directory)"

OVERWRITE_HELP = "Replace files that already exist"

IMPORT_WAREHOUSE_HELPS = [
    "Schema to import (repeatable)",
    "Directory for the model files, relative to the project directory",
    OVERWRITE_HELP,
    "Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)",
    "Leave constraint and index names out of the model files",
]

IMPORT_DDL_HELPS = [
    "Directory for the model files, relative to the project directory",
    OVERWRITE_HELP,
    "SQL dialect of the files, as an adapter type",
    "Schema for tables that name none (default: public)",
    "DDL file to import (one or more)",
]

DBT_EXPORT_HELPS = [
    "Directory for the dbt YAML files",
    OVERWRITE_HELP,
    "Also write model contracts with enforced column types and constraints",
    "Use only dbt's builtin tests, never dbt_utils tests",
    "Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write",
]

DBT_LINEAGE_HELPS = [
    "The dbt manifest.json to read",
]


def normalize(text):
    return re.sub(r"\s+", " ", text)


def run_help(argv, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)
    capsys.readouterr()
    rc = interop_task.main(list(argv))
    captured = capsys.readouterr()
    return rc, captured.out


@pytest.mark.parametrize(
    "argv",
    [
        ["import", "--help"],
        ["dbt", "--help"],
    ],
)
def test_verb_help_returns_zero(argv, monkeypatch, tmp_path, capsys):
    rc, out = run_help(argv, monkeypatch, tmp_path, capsys)
    assert rc != 3
    assert rc == 0
    assert out.strip() != ""


@pytest.mark.parametrize(
    "argv, expected_helps",
    [
        (["import", "warehouse", "--help"], IMPORT_WAREHOUSE_HELPS),
        (["import", "ddl", "--help"], IMPORT_DDL_HELPS),
        (["dbt", "export", "--help"], DBT_EXPORT_HELPS),
        (["dbt", "lineage", "--help"], DBT_LINEAGE_HELPS),
        (["dbt", "export", "-h"], DBT_EXPORT_HELPS),
    ],
)
def test_subcommand_help_text(argv, expected_helps, monkeypatch, tmp_path, capsys):
    rc, out = run_help(argv, monkeypatch, tmp_path, capsys)
    assert rc != 3
    assert rc == 0
    normalized = normalize(out)
    assert normalize(PROJECT_DIR_HELP) in normalized, (
        "missing --project-dir help in: " + repr(out)
    )
    for help_text in expected_helps:
        assert normalize(help_text) in normalized, (
            "missing help " + repr(help_text) + " in: " + repr(out)
        )