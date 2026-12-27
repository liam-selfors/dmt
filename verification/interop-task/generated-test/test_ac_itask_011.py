# hotdocs-criterion: sha256:f137159277719c71f0b2183f427c3d0088084813deca43088d33738ad7536d9d
"""AC-ITASK-011: help text of interop-task verbs and subcommands (R-ITASK-006)."""

import pytest

import interop_task


PROJECT_DIR_HELP = "Directory holding dmt_project.yml (default: the current directory)"

OVERWRITE_HELP = "Replace files that already exist"

WAREHOUSE_HELPS = [
    "Schema to import (repeatable)",
    "Directory for the model files, relative to the project directory",
    OVERWRITE_HELP,
    "Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)",
    "Leave constraint and index names out of the model files",
]

DDL_HELPS = [
    "Directory for the model files, relative to the project directory",
    OVERWRITE_HELP,
    "SQL dialect of the files, as an adapter type",
    "Schema for tables that name none (default: public)",
    "DDL file to import (one or more)",
]

EXPORT_HELPS = [
    "Directory for the dbt YAML files",
    OVERWRITE_HELP,
    "Also write model contracts with enforced column types and constraints",
    "Use only dbt's builtin tests, never dbt_utils tests",
    "Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write",
]

LINEAGE_HELPS = [
    "The dbt manifest.json to read",
]

SUBCOMMAND_HELPS = {
    "import": [
        "Write model files for the tables of a database target",
        "Write model files for the CREATE TABLE statements in SQL files",
    ],
    "dbt": [
        "Write dbt YAML (sources and tests) for the model",
        "List the dbt sources and models linked to each entity",
    ],
}


def one_spaced(text):
    return " ".join(text.split())


def run_main(argv, capsys):
    capsys.readouterr()
    try:
        code = interop_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    out = capsys.readouterr().out
    return code, out


@pytest.mark.parametrize(
    "argv,expected",
    [
        (["import", "warehouse", "--help"], WAREHOUSE_HELPS),
        (["import", "ddl", "--help"], DDL_HELPS),
        (["dbt", "export", "--help"], EXPORT_HELPS),
        (["dbt", "lineage", "--help"], LINEAGE_HELPS),
        (["dbt", "export", "-h"], EXPORT_HELPS),
    ],
)
def test_subcommand_help(monkeypatch, capsys, argv, expected):
    monkeypatch.setenv("COLUMNS", "200")
    code, out = run_main(argv, capsys)
    assert code == 0, "main returned " + repr(code) + " for " + repr(argv)
    assert code != 3
    text = one_spaced(out)
    for help_text in [PROJECT_DIR_HELP] + expected:
        assert one_spaced(help_text) in text, (
            "missing help " + repr(help_text) + " in stdout of " + repr(argv) + ": " + repr(text)
        )


@pytest.mark.parametrize("verb", ["import", "dbt"])
def test_verb_help_lists_subcommands(monkeypatch, capsys, verb):
    monkeypatch.setenv("COLUMNS", "200")
    argv = [verb, "--help"]
    code, out = run_main(argv, capsys)
    assert code == 0, "main returned " + repr(code) + " for " + repr(argv)
    assert code != 3
    text = one_spaced(out)
    for help_text in SUBCOMMAND_HELPS[verb]:
        assert one_spaced(help_text) in text, (
            "missing subcommand help " + repr(help_text) + " in stdout of " + repr(argv) + ": " + repr(text)
        )