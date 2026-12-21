# hotdocs-criterion: sha256:87ef96ff1493f67bb38abcb6d3f94a5ef71023a8c775db42a8e9760ab1d12726
"""AC-CONF-009: `dmt conformance --help` / `-h` prints the documented help
texts to stdout and makes `main` return 0 (never 3, never SystemExit)."""

import pytest

import conformance_task


PROJECT_DIR_HELP = (
    "Directory holding dmt_project.yml (default: the current directory)"
)
KEEP_HELP = "Keep the scratch schema after the run"


def _collapse(text):
    return " ".join(text.split())


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_conformance_help_prints_help_and_returns_zero(flag, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)

    try:
        rc = conformance_task.main(["conformance", flag])
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(flag))

    captured = capsys.readouterr()

    assert rc == 0, "main returned " + repr(rc) + " for " + repr(flag)
    assert rc != 3

    out = _collapse(captured.out)
    assert _collapse(PROJECT_DIR_HELP) in out, (
        "help text of --project-dir missing from stdout: " + repr(captured.out)
    )
    assert _collapse(KEEP_HELP) in out, (
        "help text of --keep missing from stdout: " + repr(captured.out)
    )


def test_both_help_flags_return_zero(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)

    results = []
    outputs = []
    for flag in ("--help", "-h"):
        try:
            rc = conformance_task.main(["conformance", flag])
        except SystemExit as exc:  # pragma: no cover - failure path
            pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(flag))
        results.append(rc)
        outputs.append(_collapse(capsys.readouterr().out))

    assert results == [0, 0]
    for out in outputs:
        assert _collapse(PROJECT_DIR_HELP) in out
        assert _collapse(KEEP_HELP) in out