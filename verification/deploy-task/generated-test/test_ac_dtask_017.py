# hotdocs-criterion: sha256:0fdeffa111fc60311a4c735e1082173cef0ca4031b29e9f051367be4b194c3ee
import re

import pytest

import deploy_task


PROJECT_DIR_HELP = "Directory holding dmt_project.yml (default: the current directory)"

HELP = {
    "--select": "Include the entities these selectors match (repeatable)",
    "--exclude": "Leave out the entities these selectors match (repeatable)",
    "--state": "Read the previous manifest from DIR/manifest.json instead of the audit table",
    "--offline": "Plan against an empty catalog without connecting",
    "--detailed-exitcode": "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)",
    "--preflight": "Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do",
    "--skip-convergence-check": "Do not re-plan after a successful apply to confirm nothing is left to change",
    "--allow-destructive": "Allow steps that drop or rebuild objects or narrow types",
    "--plan": "Apply this saved plan.json, refused when it is stale",
    "--break-lock": "Release a stale deploy lock before applying",
    "--all": "Also test constraints the target enforces natively, and NOT NULL columns",
    "--sample-size": "Violating rows to report per failing test (default: 5)",
    "--fixtures": "Run the project's constraint fixtures instead of the integrity tests",
}

VERB_ARGS = {
    "debug": [],
    "plan": ["--select", "--exclude", "--state", "--offline", "--detailed-exitcode",
             "--preflight", "--sample-size"],
    "apply": ["--select", "--exclude", "--state", "--allow-destructive", "--plan",
              "--break-lock", "--preflight", "--sample-size", "--skip-convergence-check"],
    "test": ["--select", "--exclude", "--all", "--sample-size", "--fixtures"],
    "unlock": [],
}

CASES = [(v, [v, "--help"]) for v in ["debug", "plan", "apply", "test", "unlock"]]
CASES.append(("test", ["test", "-h"]))


def normalize(text):
    return re.sub(r"\s+", " ", text)


@pytest.mark.parametrize("verb,argv", CASES, ids=[" ".join(a) for _, a in CASES])
def test_ac_dtask_017_help_text_per_verb(verb, argv, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")
    try:
        rc = deploy_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    out = capsys.readouterr().out
    assert rc == 0, "main returned " + repr(rc) + " for " + repr(argv)
    flat = normalize(out)
    expected = [PROJECT_DIR_HELP] + [HELP[a] for a in VERB_ARGS[verb]]
    for text in expected:
        assert normalize(text) in flat, (
            "help for " + repr(argv) + " lacks " + repr(text) + "; stdout was:\n" + out
        )