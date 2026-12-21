# hotdocs-criterion: sha256:a362e9d8a968773a95c375a91a348a2e229415d180175641d4db7a193ba90b0d
"""AC-CTASK-010: every verb's -h/--help prints the documented Help text to
stdout and makes main return 0."""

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

ALL_VERBS = ["parse", "compile", "ls", "lint", "deps", "clean", "schema"]


def _squash(text):
    return re.sub(r"\s+", " ", text)


def _run(argv, capsys):
    capsys.readouterr()
    try:
        rc = compile_task.main(argv)
    except SystemExit as exc:  # pragma: no cover - asserted below
        pytest.fail("main(" + repr(argv) + ") raised SystemExit(" + repr(exc.code) + ")")
    out = capsys.readouterr().out
    return rc, out


@pytest.fixture(autouse=True)
def _wide_terminal(monkeypatch, tmp_path):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("verb", ALL_VERBS)
def test_long_help_returns_zero_and_prints_help_texts(verb, capsys):
    rc, out = _run([verb, "--help"], capsys)
    assert rc == 0, "main([" + repr(verb) + ", '--help']) returned " + repr(rc)
    if verb == "schema":
        return
    squashed = _squash(out)
    expected = COMMON_HELP + VERB_EXTRA_HELP[verb]
    missing = [text for text in expected if _squash(text) not in squashed]
    assert not missing, (
        "help of " + repr(verb) + " lacks " + repr(missing) + "; stdout was:\n" + out
    )


def test_compile_short_help_returns_zero_and_prints_help_texts(capsys):
    rc, out = _run(["compile", "-h"], capsys)
    assert rc == 0, "main(['compile', '-h']) returned " + repr(rc)
    squashed = _squash(out)
    expected = COMMON_HELP + VERB_EXTRA_HELP["compile"]
    missing = [text for text in expected if _squash(text) not in squashed]
    assert not missing, "compile -h lacks " + repr(missing) + "; stdout was:\n" + out