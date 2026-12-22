# hotdocs-criterion: sha256:8706ed52cefc8e966ab631b885b6481f5c5d9c8e052e0a4dc3804ac379707392
import pytest

import dmt_cli


USAGE_LINE = "usage: dmt <verb> [args]"


def _tool_roots(tmp_path):
    return [None, str(tmp_path)]


def _call(argv, tool_root):
    if tool_root is None:
        return dmt_cli.main(list(argv))
    return dmt_cli.main(list(argv), tool_root=tool_root)


def _lines(text):
    return [line.rstrip() for line in text.splitlines()]


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_version_and_returns_0(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 0
    assert "dmt 0.1.0a5" in _lines(captured.out)


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help_prints_usage_and_every_verb_and_returns_0(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 0
    lines = _lines(captured.out)
    assert USAGE_LINE in lines

    verbs = list(dmt_cli.verbs())
    assert len(verbs) > 0
    for entry in verbs:
        verb = entry[0]
        description = entry[2]
        expected = ("  " + verb.ljust(12) + " " + description).rstrip()
        assert expected in lines, (expected, captured.out)


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [["frobnicate"], ["--nope"]])
def test_unknown_verb_or_option_returns_3(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 3
    assert "dmt: unknown verb" in captured.err
    assert ("dmt: unknown verb " + argv[0]) in captured.err
    assert USAGE_LINE in _lines(captured.err)