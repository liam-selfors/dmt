# hotdocs-criterion: sha256:882bf5881db3759e2fdedf2bedff2359c44167ea684d68fccba8c7e9921e580f
"""AC-CTASK-010: every verb's --help / -h prints the documented help text
for each of its arguments to stdout and makes main return 0."""

import re

import pytest

import compile_task


COMMON_HELP = [
    "Directory holding dmt_project.yml (default: the current directory)",
    "Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project "
    "directory, ~/.dmt, then ~/.dbt)",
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


def _norm(text):
    return re.sub(r"\s+", " ", text)


def _run(argv, capsys):
    capsys.readouterr()
    try:
        rc = compile_task.main(argv)
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main(" + repr(argv) + ") raised SystemExit(" + repr(exc.code) + ")")
    out = capsys.readouterr().out
    return rc, out


@pytest.fixture(autouse=True)
def _wide_columns(monkeypatch, tmp_path):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("verb", ["parse", "compile", "ls", "lint", "deps", "clean"])
def test_verb_help_lists_every_argument_help(verb, capsys):
    rc, out = _run([verb, "--help"], capsys)
    assert rc == 0, "main([" + repr(verb) + ", '--help']) returned " + repr(rc)
    normalized = _norm(out)
    for text in COMMON_HELP + VERB_EXTRA_HELP[verb]:
        assert _norm(text) in normalized, (
            "help text " + repr(text) + " missing from " + repr(verb) + " --help output:\n" + out
        )


def test_schema_help_returns_zero(capsys):
    rc, _out = _run(["schema", "--help"], capsys)
    assert rc == 0


def test_compile_short_h_returns_zero_and_prints_help(capsys):
    rc, out = _run(["compile", "-h"], capsys)
    assert rc == 0
    normalized = _norm(out)
    for text in COMMON_HELP + VERB_EXTRA_HELP["compile"]:
        assert _norm(text) in normalized, (
            "help text " + repr(text) + " missing from compile -h output:\n" + out
        )