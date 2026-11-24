# hotdocs-criterion: sha256:b77087f015564a1f51a2f5e6d335205f4546a89e03c7b59fcf51c82090cbff50
import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _tool_roots(tmp_path):
    return [None, str(tmp_path)]


def _call(argv, tool_root):
    if tool_root is None:
        return dmt_cli.main(list(argv))
    return dmt_cli.main(list(argv), tool_root=tool_root)


def _lines(text):
    return text.splitlines()


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_name_and_returns_zero(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 0
    combined = captured.out + captured.err
    assert "dmt 0.1.0" in [line.strip() for line in _lines(combined)]


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [[], ["help"]])
def test_help_prints_usage_and_every_verb_and_returns_zero(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 0
    combined = captured.out + captured.err
    lines = _lines(combined)
    assert USAGE in [line.strip() for line in lines]

    verbs = dmt_cli.verbs()
    assert len(verbs) > 0
    for entry in verbs:
        verb = entry[0]
        description = entry[2]
        prefix = "  " + verb.ljust(12)
        matching = [
            line
            for line in lines
            if line.startswith(prefix)
            and line.rstrip().endswith(description)
            and line[2:].split()[0] == verb
        ]
        assert matching, "no help line for verb " + repr(verb) + " in output " + repr(combined)


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [["frobnicate"], ["--nope"]])
def test_unknown_verb_or_option_returns_three(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 3
    err = captured.err
    assert "dmt: unknown verb" in err
    assert "dmt: unknown verb " + argv[0] in err
    assert USAGE in [line.strip() for line in _lines(err)]