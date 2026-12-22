# hotdocs-criterion: sha256:7ddf59fde781fb0b29c50933f63aa36d98639b91534e213a5e0d6f304b63dd24
"""AC-CLI-002: --version / help / unknown verb behaviour of dmt main()."""

import pytest

import dmt_cli


VERSION_LINE = "dmt 0.1.0a7"
USAGE_LINE = "usage: dmt <verb> [args]"


def _verb_entries():
    entries = []
    for item in dmt_cli.verbs():
        if isinstance(item, dict):
            verb, desc = item["verb"], item["description"]
        elif isinstance(item, (tuple, list)):
            verb, desc = item[0], item[2]
        else:
            verb, desc = getattr(item, "verb"), getattr(item, "description")
        entries.append((verb, desc))
    return entries


def _call(argv, tool_root, capsys):
    capsys.readouterr()
    if tool_root is None:
        rc = dmt_cli.main(list(argv))
    else:
        rc = dmt_cli.main(list(argv), tool_root=tool_root)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


@pytest.fixture(params=["default", "tmp"])
def tool_root(request, tmp_path):
    if request.param == "default":
        return None
    return str(tmp_path)


def test_verbs_nonempty():
    entries = _verb_entries()
    assert entries
    verbs = [v for v, _ in entries]
    assert "init" in verbs and "schema" in verbs


@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version(argv, tool_root, capsys):
    rc, out, err = _call(argv, tool_root, capsys)
    assert rc == 0
    lines = [l.rstrip() for l in (out + err).splitlines()]
    assert VERSION_LINE in lines


@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help(argv, tool_root, capsys):
    rc, out, err = _call(argv, tool_root, capsys)
    assert rc == 0
    lines = [l.rstrip() for l in (out + err).splitlines()]
    assert USAGE_LINE in lines
    for verb, desc in _verb_entries():
        expected = "  " + verb.ljust(12) + " " + desc
        assert expected in lines, (verb, lines)


@pytest.mark.parametrize("argv", [["frobnicate"], ["--nope"]])
def test_unknown_verb(argv, tool_root, capsys):
    rc, out, err = _call(argv, tool_root, capsys)
    assert rc == 3
    assert "dmt: unknown verb" in err
    assert ("dmt: unknown verb " + argv[0]) in err
    assert USAGE_LINE in err