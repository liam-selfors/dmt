# hotdocs-criterion: sha256:7f16b8307bcfe6f0d5581ac494d25c1551d562f4904b9f3bbe05ad61b1ebe67a
import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _verb_entries():
    entries = []
    for entry in dmt_cli.verbs():
        if isinstance(entry, dict):
            verb = entry["verb"]
            description = entry["description"]
        elif isinstance(entry, (tuple, list)):
            verb = entry[0]
            description = entry[2]
        else:
            verb = getattr(entry, "verb")
            description = getattr(entry, "description")
        entries.append((verb, description))
    return entries


def _tool_roots(tmp_path):
    return [None, str(tmp_path)]


def _call(argv, tool_root):
    if tool_root is None:
        return dmt_cli.main(list(argv))
    return dmt_cli.main(list(argv), tool_root=tool_root)


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_version_and_returns_0(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 0
    lines = [line.rstrip() for line in captured.out.splitlines()]
    assert "dmt 0.1.0a1" in lines


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help_prints_usage_and_every_verb_and_returns_0(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 0
    lines = [line.rstrip() for line in captured.out.splitlines()]
    assert USAGE in lines

    entries = _verb_entries()
    assert len(entries) > 0
    for verb, description in entries:
        expected = ("  " + verb.ljust(12) + " " + description).rstrip()
        matching = [
            line for line in lines
            if line.startswith("  " + verb + " ")
            and line[2:].split()[0] == verb
            and line.rstrip().endswith(description)
        ]
        assert matching, "no help line for verb " + repr(verb) + "; expected like " + repr(expected)
        assert any(
            line[2:14] == verb.ljust(12) for line in matching
        ), "verb " + repr(verb) + " not padded to 12 columns"


@pytest.mark.parametrize("use_tmp_root", [False, True])
@pytest.mark.parametrize("argv", [["frobnicate"], ["--nope"]])
def test_unknown_verb_or_option_returns_3(argv, use_tmp_root, tmp_path, capsys):
    tool_root = str(tmp_path) if use_tmp_root else None
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 3
    assert "dmt: unknown verb" in captured.err
    assert "dmt: unknown verb " + argv[0] in captured.err
    assert USAGE in captured.err