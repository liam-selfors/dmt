# hotdocs-criterion: sha256:8fae85af4e4b9e9a7f0cd31444503b253fb4a4aed23de79b150147edd748e902
import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _verb_entries():
    entries = []
    for item in dmt_cli.verbs():
        if isinstance(item, dict):
            entries.append((item["verb"], item["description"]))
        elif isinstance(item, (tuple, list)):
            entries.append((item[0], item[2]))
        else:
            entries.append((getattr(item, "verb"), getattr(item, "description")))
    return entries


def _tool_roots(tmp_path):
    return [None, str(tmp_path)]


def _call(argv, tool_root):
    if tool_root is None:
        return dmt_cli.main(list(argv))
    return dmt_cli.main(list(argv), tool_root=tool_root)


@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_version_and_returns_zero(argv, tmp_path, capsys):
    for tool_root in _tool_roots(tmp_path):
        capsys.readouterr()
        rc = _call(argv, tool_root)
        out = capsys.readouterr().out
        assert rc == 0
        lines = [line.strip() for line in out.splitlines()]
        assert "dmt 0.1.0a3" in lines


@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help_prints_usage_and_every_verb_and_returns_zero(argv, tmp_path, capsys):
    entries = _verb_entries()
    assert entries, "verbs() must list at least one verb"
    for tool_root in _tool_roots(tmp_path):
        capsys.readouterr()
        rc = _call(argv, tool_root)
        out = capsys.readouterr().out
        assert rc == 0
        lines = out.splitlines()
        assert any(line.strip() == USAGE for line in lines), out
        for verb, description in entries:
            expected = "  " + verb.ljust(12) + " " + description
            matching = [
                line
                for line in lines
                if line.rstrip() == expected.rstrip()
                or (
                    line.startswith("  ")
                    and line.split()
                    and line.split()[0] == verb
                    and line.rstrip().endswith(description)
                )
            ]
            assert matching, "no help line for verb " + repr(verb) + " in " + repr(out)


@pytest.mark.parametrize("argv", [["frobnicate"], ["--nope"]])
def test_unknown_verb_or_option_returns_three(argv, tmp_path, capsys):
    for tool_root in _tool_roots(tmp_path):
        capsys.readouterr()
        rc = _call(argv, tool_root)
        err = capsys.readouterr().err
        assert rc == 3
        assert "dmt: unknown verb" in err
        assert "dmt: unknown verb " + argv[0] in err
        assert USAGE in err