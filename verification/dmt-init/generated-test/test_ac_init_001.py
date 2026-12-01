# hotdocs-criterion: sha256:cb7501d4acba7ec606f6c9860b02a28488faf2e0d880472a05cb6f0aa6cf89a1
"""AC-INIT-001: usage errors of `dmt init` return 3 with usage on stderr."""

import pytest

import dmt_init


CASES = [
    ["init"],
    ["init", "9bad"],
    ["init", "shop", "--adapter", "mysql"],
    ["init", "shop", "--colour"],
    ["init", "shop", "--dir"],
]


@pytest.mark.parametrize("argv", CASES, ids=[" ".join(a) for a in CASES])
def test_usage_errors_return_3_with_usage_on_stderr(argv, tmp_path, monkeypatch, capsys):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    assert list(workdir.iterdir()) == []

    try:
        rc = dmt_init.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - a raise is a failure
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") instead of returning 3")

    captured = capsys.readouterr()
    assert rc == 3, "expected exit code 3 for " + repr(argv) + ", got " + repr(rc)
    assert "usage" in captured.err.lower(), (
        "expected usage on stderr for " + repr(argv) + ", got stderr " + repr(captured.err)
    )