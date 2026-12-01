# hotdocs-criterion: sha256:866916991b58db9b71625c539bec3c4c34d49cc7c49a7f4f40ea81f0c9bd9213
"""AC-DTASK-017: `--help` / `-h` after each deploy-task verb prints every
argument's exact Help text to stdout and makes `main` return 0."""

import re

import pytest

import deploy_task


PROJECT_DIR_HELP = (
    "Directory holding dmt_project.yml (default: the current directory)"
)
SELECT_HELP = "Include the entities these selectors match (repeatable)"
EXCLUDE_HELP = "Leave out the entities these selectors match (repeatable)"
STATE_HELP = (
    "Read the previous manifest from DIR/manifest.json instead of the audit table"
)
OFFLINE_HELP = "Plan against an empty catalog without connecting"
ALLOW_DESTRUCTIVE_HELP = "Allow steps that drop or rebuild objects or narrow types"
PLAN_HELP = "Apply this saved plan.json, refused when it is stale"
BREAK_LOCK_HELP = "Release a stale deploy lock before applying"
ALL_HELP = (
    "Also test constraints the target enforces natively, and NOT NULL columns"
)
SAMPLE_SIZE_HELP = "Violating rows to report per failing test (default: 5)"

EXPECTED = {
    "debug": [PROJECT_DIR_HELP],
    "plan": [PROJECT_DIR_HELP, SELECT_HELP, EXCLUDE_HELP, STATE_HELP, OFFLINE_HELP],
    "apply": [
        PROJECT_DIR_HELP,
        SELECT_HELP,
        EXCLUDE_HELP,
        STATE_HELP,
        ALLOW_DESTRUCTIVE_HELP,
        PLAN_HELP,
        BREAK_LOCK_HELP,
    ],
    "test": [PROJECT_DIR_HELP, SELECT_HELP, EXCLUDE_HELP, ALL_HELP, SAMPLE_SIZE_HELP],
    "unlock": [PROJECT_DIR_HELP],
}


def _squash(text):
    return re.sub(r"\s+", " ", text)


CASES = [([verb, "--help"], verb) for verb in ["debug", "plan", "apply", "test", "unlock"]]
CASES.append((["test", "-h"], "test"))


@pytest.mark.parametrize(
    "argv,verb", CASES, ids=[" ".join(argv) for argv, _ in CASES]
)
def test_help_prints_every_argument_help(argv, verb, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")

    try:
        rc = deploy_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))

    captured = capsys.readouterr()
    assert rc == 0, "main returned " + repr(rc) + " for " + repr(argv)

    out = _squash(captured.out)
    for help_text in EXPECTED[verb]:
        assert _squash(help_text) in out, (
            "help text " + repr(help_text) + " missing from stdout of "
            + repr(argv) + ":\n" + captured.out
        )