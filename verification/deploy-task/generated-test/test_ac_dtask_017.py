# hotdocs-criterion: sha256:b5fa006ddce8b86241d666d812626d3b9ec3baec4442e87715182d27611525b4
import re

import pytest

import deploy_task


PROJECT_DIR = "Directory holding dmt_project.yml (default: the current directory)"

SELECT = "Include the entities these selectors match (repeatable)"
EXCLUDE = "Leave out the entities these selectors match (repeatable)"
STATE = "Read the previous manifest from DIR/manifest.json instead of the audit table"
OFFLINE = "Plan against an empty catalog without connecting"
DETAILED = "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)"
PREFLIGHT = (
    "Count existing rows that violate each constraint the plan would enforce, "
    "and stop before applying if any do"
)
SKIP_CONV = "Do not re-plan after a successful apply to confirm nothing is left to change"
ALLOW_DESTRUCTIVE = "Allow steps that drop or rebuild objects or narrow types"
PLAN_FILE = "Apply this saved plan.json, refused when it is stale"
BREAK_LOCK = "Release a stale deploy lock before applying"
ALL = "Also test constraints the target enforces natively, and NOT NULL columns"
SAMPLE_SIZE = "Violating rows to report per failing test (default: 5)"
FIXTURES = "Run the project's constraint fixtures instead of the integrity tests"


EXPECTED = {
    "debug": [PROJECT_DIR],
    "plan": [
        PROJECT_DIR, SELECT, EXCLUDE, STATE, OFFLINE, DETAILED, PREFLIGHT, SAMPLE_SIZE,
    ],
    "apply": [
        PROJECT_DIR, SELECT, EXCLUDE, STATE, ALLOW_DESTRUCTIVE, PLAN_FILE, BREAK_LOCK,
        PREFLIGHT, SAMPLE_SIZE, SKIP_CONV,
    ],
    "test": [PROJECT_DIR, SELECT, EXCLUDE, ALL, SAMPLE_SIZE, FIXTURES],
    "unlock": [PROJECT_DIR],
}


def _norm(text):
    return re.sub(r"\s+", " ", text)


CASES = [([verb, "--help"], verb) for verb in ["debug", "plan", "apply", "test", "unlock"]]
CASES.append((["test", "-h"], "test"))


@pytest.mark.parametrize("argv,verb", CASES, ids=[" ".join(c[0]) for c in CASES])
def test_ac_dtask_017_help_text(argv, verb, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)

    try:
        rc = deploy_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))

    captured = capsys.readouterr()
    assert rc == 0, "main returned " + repr(rc) + " for " + repr(argv)

    out = _norm(captured.out)
    for text in EXPECTED[verb]:
        assert _norm(text) in out, (
            "help text " + repr(text) + " missing from stdout of " + repr(argv)
            + ":\n" + captured.out
        )