# hotdocs-criterion: sha256:a443c341acc8888b5fc5511dd1a36de8ace205886c6a2ff2d9aa6d685e33f330
"""AC-CLI-002: version, help and unknown-verb handling of the dmt CLI."""

import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _lines(text):
    return [line.rstrip("\r") for line in text.splitlines()]


def _verb_line_matches(line, verb, description):
    if not line.startswith("  " + verb + " "):
        return False
    rest = line[2:]
    parts = rest.split(None, 1)
    if parts != [verb, description]:
        return False
    # The verb is padded to 12 characters before the description.
    desc_start = rest.index(description, len(verb))
    return desc_start >= 12 and rest[:desc_start].strip() == verb


@pytest.fixture(params=["default", "tmp"])
def tool_root(request, tmp_path):
    if request.param == "default":
        return None
    root = tmp_path / "toolroot"
    root.mkdir()
    return str(root)


def _call(argv, tool_root):
    if tool_root is None:
        return dmt_cli.main(list(argv))
    return dmt_cli.main(list(argv), tool_root=tool_root)


@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_version_and_returns_0(argv, tool_root, capsys):
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 0
    assert "dmt 0.1.0a6" in _lines(captured.out)


@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help_prints_usage_and_every_verb_and_returns_0(argv, tool_root, capsys):
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 0
    lines = _lines(captured.out) + _lines(captured.err)
    assert USAGE in lines

    verbs = dmt_cli.verbs()
    assert len(verbs) > 0
    for entry in verbs:
        verb = entry[0]
        description = entry[2]
        assert any(_verb_line_matches(line, verb, description) for line in lines), (
            "no help line for verb " + repr(verb) + " in output:\n" + captured.out
        )


@pytest.mark.parametrize("argv", [["frobnicate"], ["--nope"]])
def test_unknown_verb_or_option_returns_3(argv, tool_root, capsys):
    rc = _call(argv, tool_root)
    captured = capsys.readouterr()
    assert rc == 3
    err_lines = _lines(captured.err)
    assert any(
        line.startswith("dmt: unknown verb") and argv[0] in line for line in err_lines
    ), captured.err
    assert "dmt: unknown verb " + argv[0] in captured.err
    assert USAGE in err_lines