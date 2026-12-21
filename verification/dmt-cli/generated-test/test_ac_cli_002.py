# hotdocs-criterion: sha256:1e20500686032b80ac3b79cc7deaed38785fd8b5914e376a427dec1d1a55c6de
"""AC-CLI-002: version, help and unknown-verb handling of `dmt` (R-CLI-002)."""

import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _verb_rows():
    rows = []
    for entry in dmt_cli.verbs():
        if isinstance(entry, dict):
            rows.append((entry["verb"], entry["description"]))
        else:
            rows.append((entry[0], entry[2]))
    return rows


@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_version_and_returns_zero(argv, tmp_path, capsys):
    code = dmt_cli.main(list(argv), tool_root=str(tmp_path))
    captured = capsys.readouterr()
    assert code == 0
    lines = [line.strip() for line in (captured.out + captured.err).splitlines()]
    assert "dmt 0.1.0a4" in lines


@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help_prints_usage_and_every_verb_and_returns_zero(argv, tmp_path, capsys):
    code = dmt_cli.main(list(argv), tool_root=str(tmp_path))
    captured = capsys.readouterr()
    assert code == 0
    text = captured.out + captured.err
    lines = text.splitlines()
    assert USAGE in [line.rstrip() for line in lines]
    rows = _verb_rows()
    assert rows, "verbs() must list at least one verb"
    stripped = [line.rstrip() for line in lines]
    for verb, description in rows:
        expected = ("  " + verb.ljust(12) + " " + description).rstrip()
        assert expected in stripped, (verb, text)


@pytest.mark.parametrize("argv,bad", [(["frobnicate"], "frobnicate"), (["--nope"], "--nope")])
def test_unknown_verb_returns_three_with_message_on_stderr(argv, bad, tmp_path, capsys):
    code = dmt_cli.main(list(argv), tool_root=str(tmp_path))
    captured = capsys.readouterr()
    assert code == 3
    assert "dmt: unknown verb" in captured.err
    assert "dmt: unknown verb " + bad in captured.err
    assert USAGE in captured.err