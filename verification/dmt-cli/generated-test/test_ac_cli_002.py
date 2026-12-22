# hotdocs-criterion: sha256:3b29e912e7fee56cbd9470eecbac07fb61159dd4de12076118a940c021b6ca7d
"""AC-CLI-002: version, help and unknown-verb handling of dmt main()."""

import pytest

import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _verb_rows():
    rows = []
    for entry in dmt_cli.verbs():
        if isinstance(entry, dict):
            rows.append((entry["verb"], entry["description"]))
        elif isinstance(entry, (tuple, list)):
            rows.append((entry[0], entry[2]))
        else:
            rows.append((getattr(entry, "verb"), getattr(entry, "description")))
    return rows


@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_prints_version_and_returns_0(argv, tmp_path, capsys):
    rc = dmt_cli.main(list(argv), tool_root=str(tmp_path))
    out = capsys.readouterr().out
    assert rc == 0
    assert "dmt 0.1.0a7" in out.splitlines() or out.strip() == "dmt 0.1.0a7"


@pytest.mark.parametrize("argv", [[], ["help"], ["--help"], ["-h"]])
def test_help_prints_usage_and_every_verb_and_returns_0(argv, tmp_path, capsys):
    rc = dmt_cli.main(list(argv), tool_root=str(tmp_path))
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert USAGE in [line.rstrip() for line in lines]

    rows = _verb_rows()
    assert rows, "verbs() returned no verbs"
    for verb, description in rows:
        prefix = "  " + verb.ljust(12)
        matching = [
            line
            for line in lines
            if line.startswith(prefix)
            and line[len(prefix):].strip() == description
        ]
        assert len(matching) == 1, (
            "expected exactly one help line for verb " + repr(verb)
            + " with description " + repr(description) + "; got:\n" + out
        )


@pytest.mark.parametrize("bad", ["frobnicate", "--nope"])
def test_unknown_verb_or_option_returns_3(bad, tmp_path, capsys):
    rc = dmt_cli.main([bad], tool_root=str(tmp_path))
    captured = capsys.readouterr()
    assert rc == 3
    err = captured.err
    assert "dmt: unknown verb" in err
    assert ("dmt: unknown verb " + bad) in err
    assert USAGE in [line.rstrip() for line in err.splitlines()]