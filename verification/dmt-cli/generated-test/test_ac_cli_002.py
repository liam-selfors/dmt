# hotdocs-criterion: sha256:844f120fae4fd7647375c3717f65c267a9ed2651294d14a160e98d773d0a4696
import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _verb_rows():
    rows = list(dmt_cli.verbs())
    assert rows, "verbs() returned no verbs"
    out = []
    for row in rows:
        row = tuple(row)
        assert len(row) == 3, row
        out.append((row[0], row[1], row[2]))
    return out


@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_version_and_returns_0(argv, tmp_path, capsys):
    rc = dmt_cli.main(list(argv), tool_root=str(tmp_path))
    captured = capsys.readouterr()
    assert rc == 0
    lines = [line.strip() for line in captured.out.splitlines() if line.strip()]
    assert "dmt 0.1.0a2" in lines, captured.out


@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help_prints_usage_and_every_verb_and_returns_0(argv, tmp_path, capsys):
    rc = dmt_cli.main(list(argv), tool_root=str(tmp_path))
    captured = capsys.readouterr()
    assert rc == 0
    out_lines = captured.out.splitlines()
    assert any(line.strip() == USAGE for line in out_lines), captured.out

    for verb, _slug, description in _verb_rows():
        matching = [
            line
            for line in out_lines
            if line.startswith("  ")
            and line.split()
            and line.split()[0] == verb
            and line.rstrip().endswith(description)
        ]
        assert matching, "no help line for verb " + repr(verb) + " in " + repr(captured.out)
        expected = "  " + verb.ljust(12) + " " + description
        assert any(line.rstrip() == expected for line in matching), (
            "help line for " + repr(verb) + " not formatted as " + repr(expected)
            + ": " + repr(matching)
        )


@pytest.mark.parametrize("bad", ["frobnicate", "--nope"])
def test_unknown_verb_or_option_returns_3(bad, tmp_path, capsys):
    rc = dmt_cli.main([bad], tool_root=str(tmp_path))
    captured = capsys.readouterr()
    assert rc == 3
    assert "dmt: unknown verb" in captured.err, captured.err
    assert ("dmt: unknown verb " + bad) in captured.err, captured.err
    assert any(line.strip() == USAGE for line in captured.err.splitlines()), captured.err