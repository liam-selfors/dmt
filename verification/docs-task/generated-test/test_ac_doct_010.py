# hotdocs-criterion: sha256:c2ebec73aaed463dcdcf1f26997d8fb44c5f3b5b20f7f01a6022255a687b66a9
"""AC-DOCT-010: every docs/erd subcommand prints its argparse help to stdout,
returns 0, and carries exactly the Help-table text for each argument."""

import re

import pytest

import docs_task


PROJECT_DIR_HELP = "Directory holding dmt_project.yml (default: the current directory)"

DOCS_GENERATE_HELP = [
    "Overlay target/plan.json on the diagram and add a Changes tab",
    "Link entities to the dbt sources and models in this manifest.json",
    "Introspect the target and write target/catalog.json",
    'Page title (default: the project name and "data model")',
]

DOCS_SERVE_HELP = [
    "Address to listen on (default: 127.0.0.1)",
    "Port to listen on (default: 8080)",
    "Open the site in a web browser",
]

ERD_EXPORT_HELP = [
    "Diagram format: mermaid, dbml, plantuml, dot or svg",
    "Columns shown: all (default), keys or none",
    "Include the entities these selectors match (repeatable)",
    "Leave out the entities these selectors match (repeatable)",
    "Write the diagram to FILE instead of stdout",
    "Write nothing; exit 1 with a diff when FILE differs from the diagram dmt would write",
]


def normalize(text):
    return re.sub(r"\s+", " ", text)


def run_help(argv, capsys):
    capsys.readouterr()
    try:
        rc = docs_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    captured = capsys.readouterr()
    return rc, captured.out


@pytest.fixture(autouse=True)
def wide_columns(monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")


def test_docs_verb_help_returns_zero(capsys):
    rc, out = run_help(["docs", "--help"], capsys)
    assert rc == 0
    assert out.strip() != ""


@pytest.mark.parametrize(
    "argv, expected",
    [
        (["docs", "generate", "--help"], DOCS_GENERATE_HELP),
        (["docs", "serve", "--help"], DOCS_SERVE_HELP),
        (["erd", "export", "--help"], ERD_EXPORT_HELP),
        (["erd", "export", "-h"], ERD_EXPORT_HELP),
    ],
)
def test_subcommand_help_texts(argv, expected, capsys):
    rc, out = run_help(argv, capsys)
    assert rc == 0
    flat = normalize(out)
    assert normalize(PROJECT_DIR_HELP) in flat, (
        "missing --project-dir help in output of " + repr(argv) + ": " + repr(flat)
    )
    for text in expected:
        assert normalize(text) in flat, (
            "missing help " + repr(text) + " in output of " + repr(argv) + ": " + repr(flat)
        )