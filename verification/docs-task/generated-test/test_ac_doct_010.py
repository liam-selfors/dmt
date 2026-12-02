# hotdocs-criterion: sha256:74fc8ca22d7a9fbf08738c9eca2a96aedce4247ada350d1f0e78c3e12ddd8ef4
"""AC-DOCT-010: every docs/erd option carries its Help-table text, and -h/--help prints it and returns 0."""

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


def _norm(text):
    return " ".join(text.split())


def _run(argv, capsys):
    capsys.readouterr()
    try:
        rc = docs_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main(" + repr(argv) + ") raised SystemExit(" + repr(exc.code) + ")")
    out = capsys.readouterr().out
    return rc, out


@pytest.fixture(autouse=True)
def _wide_columns(monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")


def test_docs_verb_help_returns_zero(capsys):
    rc, out = _run(["docs", "--help"], capsys)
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
def test_subcommand_help_contains_help_texts(argv, expected, capsys):
    rc, out = _run(argv, capsys)
    assert rc == 0
    normalized = _norm(out)
    for text in [PROJECT_DIR_HELP] + expected:
        assert _norm(text) in normalized, (
            "help of " + repr(argv) + " lacks " + repr(text) + "\n---\n" + out
        )