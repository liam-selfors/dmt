# hotdocs-criterion: sha256:3fa6ea70faa66ff4c8788e6d6df9e436c7ca0261a25e138ca5a2c514bdb59106
import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _tool_root_kwargs(kind, tmp_path):
    if kind == "default":
        return {}
    return {"tool_root": str(tmp_path)}


TOOL_ROOT_KINDS = ["default", "tmp"]


def _verb_rows():
    rows = list(dmt_cli.verbs())
    assert rows, "verbs() returned no verbs"
    result = []
    for row in rows:
        row = tuple(row)
        assert len(row) == 3, "verbs() entries must be (verb, component, description)"
        result.append((row[0], row[1], row[2]))
    return result


def test_verbs_matches_interface_table():
    rows = _verb_rows()
    names = [r[0] for r in rows]
    assert names == [
        "init", "debug", "deps", "parse", "compile", "ls", "lint", "plan",
        "apply", "test", "unlock", "import", "dbt", "docs", "erd",
        "conformance", "clean", "schema",
    ]


@pytest.mark.parametrize("kind", TOOL_ROOT_KINDS)
@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_and_returns_zero(kind, argv, tmp_path, capsys):
    rc = dmt_cli.main(list(argv), **_tool_root_kwargs(kind, tmp_path))
    captured = capsys.readouterr()
    assert rc == 0
    lines = [line.rstrip() for line in captured.out.splitlines()]
    assert "dmt 0.1.0" in lines, captured.out


@pytest.mark.parametrize("kind", TOOL_ROOT_KINDS)
@pytest.mark.parametrize("argv", [[], ["help"]])
def test_help_prints_usage_and_every_verb(kind, argv, tmp_path, capsys):
    rc = dmt_cli.main(list(argv), **_tool_root_kwargs(kind, tmp_path))
    captured = capsys.readouterr()
    assert rc == 0
    lines = captured.out.splitlines()
    stripped = [line.rstrip() for line in lines]
    assert USAGE in stripped, captured.out
    for verb, _component, description in _verb_rows():
        prefix = "  " + verb.ljust(12)
        matches = [
            line for line in lines
            if line.startswith(prefix)
            and line.rstrip().endswith(description)
            and line[2:].split()[0] == verb
        ]
        assert len(matches) == 1, (
            "expected exactly one help line for verb " + repr(verb)
            + " in output:\n" + captured.out
        )


@pytest.mark.parametrize("kind", TOOL_ROOT_KINDS)
@pytest.mark.parametrize("bad", ["frobnicate", "--nope"])
def test_unknown_verb_or_option_returns_three(kind, bad, tmp_path, capsys):
    rc = dmt_cli.main([bad], **_tool_root_kwargs(kind, tmp_path))
    captured = capsys.readouterr()
    assert rc == 3
    err_lines = [line.rstrip() for line in captured.err.splitlines()]
    assert "dmt: unknown verb " + bad in err_lines, captured.err
    assert USAGE in err_lines, captured.err