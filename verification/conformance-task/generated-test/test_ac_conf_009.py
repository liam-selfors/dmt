# hotdocs-criterion: sha256:4651a6f32cb5e4650c8d075aeb8703c7d5c51dfa4ca7c5f74ae336e70b35313d
"""AC-CONF-009: `dmt conformance --help` / `-h` print the documented help to
stdout and make `main` return 0 (never 3, never raising SystemExit)."""

import pytest

import conformance_task


PROJECT_DIR_HELP = (
    "Directory holding dmt_project.yml (default: the current directory)"
)
KEEP_HELP = "Keep the scratch schema after the run"


def _collapse(text):
    return " ".join(text.split())


def _run_main(argv):
    try:
        return conformance_task.main(argv)
    except SystemExit as exc:  # the requirement forbids raising SystemExit
        pytest.fail(
            "main(" + repr(argv) + ") raised SystemExit(" + repr(exc.code)
            + ") instead of returning"
        )


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_conformance_help_returns_zero_and_prints_help(flag, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")

    rc = _run_main(["conformance", flag])

    captured = capsys.readouterr()
    assert rc != 3, "help returned the usage-error exit code 3"
    assert rc == 0, "expected exit code 0, got " + repr(rc)

    out = _collapse(captured.out)
    assert _collapse(PROJECT_DIR_HELP) in out, (
        "--project-dir help text missing from stdout: " + repr(captured.out)
    )
    assert _collapse(KEEP_HELP) in out, (
        "--keep help text missing from stdout: " + repr(captured.out)
    )


def test_conformance_both_help_flags(monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")

    outputs = []
    for flag in ("--help", "-h"):
        rc = _run_main(["conformance", flag])
        captured = capsys.readouterr()
        assert rc == 0, flag + " returned " + repr(rc)
        outputs.append(_collapse(captured.out))

    for out in outputs:
        assert _collapse(PROJECT_DIR_HELP) in out
        assert _collapse(KEEP_HELP) in out