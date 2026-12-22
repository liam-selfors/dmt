# hotdocs-criterion: sha256:cb46e1f0e69b35994ea3999b63bd153d614231cf153abb1a1829b5b17fbf58ea
import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"

TABLE_VERBS = [
    "init", "debug", "deps", "parse", "compile", "ls", "lint", "plan",
    "apply", "test", "unlock", "import", "dbt", "docs", "erd",
    "conformance", "clean", "schema",
]


def _call(argv, tool_root):
    if tool_root is None:
        return dmt_cli.main(list(argv))
    return dmt_cli.main(list(argv), tool_root=tool_root)


def _lines(text):
    return [line.rstrip() for line in text.splitlines()]


@pytest.fixture(params=["default", "tmp"])
def tool_root(request, tmp_path):
    if request.param == "default":
        return None
    root = tmp_path / "tool-root"
    root.mkdir()
    return str(root)


def test_verbs_order_matches_table():
    names = [v[0] for v in dmt_cli.verbs()]
    assert names == TABLE_VERBS
    for v in dmt_cli.verbs():
        assert len(v) == 3


@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version(argv, tool_root, capsys):
    rc = _call(argv, tool_root)
    out, err = capsys.readouterr()
    assert rc == 0
    assert "dmt 0.1.0a5" in _lines(out + err)


@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help(argv, tool_root, capsys):
    rc = _call(argv, tool_root)
    out, err = capsys.readouterr()
    assert rc == 0
    lines = _lines(out + err)
    assert USAGE in lines
    verbs = dmt_cli.verbs()
    assert len(verbs) == len(TABLE_VERBS)
    for v in verbs:
        verb, description = v[0], v[2]
        expected = ("  " + verb.ljust(12) + " " + description).rstrip()
        assert expected in lines, (verb, lines)


@pytest.mark.parametrize("argv", [["frobnicate"], ["--nope"]])
def test_unknown_verb(argv, tool_root, capsys):
    rc = _call(argv, tool_root)
    out, err = capsys.readouterr()
    assert rc == 3
    err_lines = _lines(err)
    assert ("dmt: unknown verb " + argv[0]) in err_lines
    assert USAGE in err_lines