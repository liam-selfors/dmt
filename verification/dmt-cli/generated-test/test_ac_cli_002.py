import dmt_cli

import pytest


def _item(value, index, name):
    if isinstance(value, dict):
        return value[name]
    if isinstance(value, (tuple, list)):
        return value[index]
    return getattr(value, name)


def _verb_rows():
    rows = []
    for v in dmt_cli.verbs():
        verb = _item(v, 0, "verb")
        desc = _item(v, 2, "description")
        rows.append((verb, desc))
    return rows


def _run(argv, tool_root, capsys):
    capsys.readouterr()
    rc = dmt_cli.main(list(argv), tool_root=tool_root)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


@pytest.mark.parametrize("argv", [["--version"], ["-V"]])
def test_version_flags_print_version_and_return_zero(argv, tmp_path, capsys):
    rc, out, err = _run(argv, str(tmp_path), capsys)
    assert rc == 0
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    assert "dmt 0.1.0" in lines, (out, err)


@pytest.mark.parametrize("argv", [[], ["help"]])
def test_no_args_and_help_print_usage_and_every_verb(argv, tmp_path, capsys):
    rc, out, err = _run(argv, str(tmp_path), capsys)
    assert rc == 0
    lines = out.splitlines()
    assert any(ln.strip() == "usage: dmt <verb> [args]" for ln in lines), out

    rows = _verb_rows()
    assert rows, "verbs() must not be empty"
    for verb, desc in rows:
        matched = False
        for ln in lines:
            if not ln.startswith("  "):
                continue
            parts = ln.split(None, 1)
            if len(parts) == 2 and parts[0] == verb and parts[1].strip() == desc:
                assert ln.startswith("  " + verb.ljust(12)), ln
                matched = True
                break
        assert matched, "no help line for verb %r in output:\n%s" % (verb, out)


@pytest.mark.parametrize("argv,bad", [(["frobnicate"], "frobnicate"), (["--nope"], "--nope")])
def test_unknown_verb_or_option_returns_three(argv, bad, tmp_path, capsys):
    rc, out, err = _run(argv, str(tmp_path), capsys)
    assert rc == 3
    assert "dmt: unknown verb" in err, (out, err)
    assert "dmt: unknown verb %s" % bad in err, (out, err)
    assert "usage: dmt <verb> [args]" in err, (out, err)