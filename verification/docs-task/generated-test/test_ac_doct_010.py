# hotdocs-criterion: sha256:1d276e73d1595fc737da1dc2a97a8520b4f740388878e85d907e5aa7e6d0d59e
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
]


def normalize(text):
    return " ".join(text.split())


def run_help(argv, capsys):
    capsys.readouterr()
    try:
        rc = docs_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        raise AssertionError(
            "main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv)
        )
    out = capsys.readouterr().out
    return rc, out


def assert_contains_all(out, expected, argv):
    norm = normalize(out)
    for text in [PROJECT_DIR_HELP] + list(expected):
        assert normalize(text) in norm, (
            "help text " + repr(text) + " missing from output of " + repr(argv)
            + ":\n" + out
        )


def test_ac_doct_010_help_texts(monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")

    # Verb-level help
    rc, out = run_help(["docs", "--help"], capsys)
    assert rc == 0

    # docs generate
    argv = ["docs", "generate", "--help"]
    rc, out = run_help(argv, capsys)
    assert rc == 0
    assert_contains_all(out, DOCS_GENERATE_HELP, argv)

    # docs serve
    argv = ["docs", "serve", "--help"]
    rc, out = run_help(argv, capsys)
    assert rc == 0
    assert_contains_all(out, DOCS_SERVE_HELP, argv)

    # erd export, --help and -h
    for flag in ("--help", "-h"):
        argv = ["erd", "export", flag]
        rc, out = run_help(argv, capsys)
        assert rc == 0
        assert_contains_all(out, ERD_EXPORT_HELP, argv)