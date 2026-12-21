# hotdocs-criterion: sha256:95190ea60a4f3b3fdd9360208ac2969045dc6754f89c1f620ce5ec927c1c718c
import re

import pytest

import interop_task


PROJECT_DIR_HELP = "Directory holding dmt_project.yml (default: the current directory)"

HELP = {
    "schema": "Schema to import (repeatable)",
    "out_import": "Directory for the model files, relative to the project directory",
    "overwrite": "Replace files that already exist",
    "fold_case": "Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)",
    "no_constraint_names": "Leave constraint names out of the model files",
    "dialect": "SQL dialect of the files, as an adapter type",
    "default_schema": "Schema for tables that name none (default: public)",
    "file": "DDL file to import (one or more)",
    "out_dbt": "Directory for the dbt YAML files",
    "contracts": "Also write model contracts with enforced column types and constraints",
    "no_dbt_utils": "Use only dbt's builtin tests, never dbt_utils tests",
    "check": "Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write",
    "dbt_manifest": "The dbt manifest.json to read",
}

SUBCOMMAND_HELPS = {
    ("import", "warehouse", "--help"): [
        HELP["schema"],
        HELP["out_import"],
        HELP["overwrite"],
        HELP["fold_case"],
        HELP["no_constraint_names"],
    ],
    ("import", "ddl", "--help"): [
        HELP["dialect"],
        HELP["out_import"],
        HELP["default_schema"],
        HELP["overwrite"],
        HELP["file"],
    ],
    ("dbt", "export", "--help"): [
        HELP["out_dbt"],
        HELP["contracts"],
        HELP["no_dbt_utils"],
        HELP["overwrite"],
        HELP["check"],
    ],
    ("dbt", "lineage", "--help"): [
        HELP["dbt_manifest"],
    ],
    ("dbt", "export", "-h"): [
        HELP["out_dbt"],
        HELP["contracts"],
        HELP["no_dbt_utils"],
        HELP["overwrite"],
        HELP["check"],
    ],
}


def norm(text):
    return re.sub(r"\s+", " ", text)


def run_main(argv, capsys):
    capsys.readouterr()
    try:
        rc = interop_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    captured = capsys.readouterr()
    return rc, captured.out


@pytest.mark.parametrize("argv", [("import", "--help"), ("dbt", "--help")])
def test_verb_help_returns_zero(argv, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")
    rc, out = run_main(argv, capsys)
    assert rc == 0, "expected 0 for " + repr(argv) + ", got " + repr(rc)
    assert rc != 3


@pytest.mark.parametrize("argv", list(SUBCOMMAND_HELPS.keys()))
def test_subcommand_help_carries_help_texts(argv, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")
    rc, out = run_main(argv, capsys)
    assert rc == 0, "expected 0 for " + repr(argv) + ", got " + repr(rc)
    assert rc != 3
    normalized = norm(out)
    expected = [PROJECT_DIR_HELP] + SUBCOMMAND_HELPS[argv]
    for text in expected:
        assert norm(text) in normalized, (
            "help of " + repr(argv) + " lacks " + repr(text) + "; stdout was " + repr(out)
        )