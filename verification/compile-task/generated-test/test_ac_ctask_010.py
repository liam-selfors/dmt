# hotdocs-criterion: sha256:a362e9d8a968773a95c375a91a348a2e229415d180175641d4db7a193ba90b0d
"""AC-CTASK-010: every verb's -h/--help prints the Help table texts to stdout and main returns 0."""

import re

import pytest

import compile_task


COMMON_HELP = [
    "Directory holding dmt_project.yml (default: the current directory)",
    "Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project directory, ~/.dmt, then ~/.dbt)",
    "Target of the profile to use (default: DMT_TARGET, then the profile's target)",
    "Project variables as a YAML mapping, e.g. '{region: eu}'",
    "Log output format: text or json",
    "Lowest log level shown: debug, info, warn or error (default: info)",
]

SELECT_HELP = "Include the nodes these selectors match (repeatable)"
EXCLUDE_HELP = "Leave out the nodes these selectors match (repeatable)"
STATE_HELP = "Directory holding a previous manifest.json, compared by state: selectors"
OUTPUT_HELP = "Output format: name (default), id, path or json"
UPGRADE_HELP = "Ignore package-lock.yml and resolve every package again"

VERB_EXTRA_HELP = {
    "parse": [],
    "compile": [SELECT_HELP, EXCLUDE_HELP, STATE_HELP],
    "ls": [SELECT_HELP, EXCLUDE_HELP, STATE_HELP, OUTPUT_HELP],
    "lint": [SELECT_HELP, EXCLUDE_HELP],
    "deps": [UPGRADE_HELP],
    "clean": [],
}


def _squash(text):
    return re.sub(r"\s+", " ", text)


def _run(argv, capsys):
    try:
        rc = compile_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    out = capsys.readouterr().out
    return rc, out


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize(
    "argv",
    [[v, "--help"] for v in ["parse", "compile", "ls", "lint", "deps", "clean"]]
    + [["compile", "-h"]],
    ids=lambda a: " ".join(a),
)
def test_verb_help_contains_help_texts(argv, capsys):
    rc, out = _run(argv, capsys)
    assert rc == 0, "main returned " + repr(rc) + " for " + repr(argv)
    squashed = _squash(out)
    verb = argv[0]
    for text in COMMON_HELP + VERB_EXTRA_HELP[verb]:
        assert _squash(text) in squashed, (
            "help text " + repr(text) + " missing from stdout of " + repr(argv) + ":\n" + out
        )


def test_schema_help_returns_zero(capsys):
    rc, _out = _run(["schema", "--help"], capsys)
    assert rc == 0