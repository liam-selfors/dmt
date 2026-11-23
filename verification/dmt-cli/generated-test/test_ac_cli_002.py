# hotdocs-criterion: sha256:4ec3ac503a48013921b6c15c0912d8736d5c3a1febb1d6f67b083fbb4c0535f9
import dmt_cli


USAGE = "usage: dmt <verb> [args]"


def _verb_and_description(entry):
    if isinstance(entry, dict):
        return entry["verb"], entry["description"]
    if isinstance(entry, (tuple, list)):
        return entry[0], entry[2]
    return getattr(entry, "verb"), getattr(entry, "description")


def _run(argv, tool_root, capsys):
    capsys.readouterr()
    rc = dmt_cli.main(list(argv), tool_root=tool_root)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def test_version_flags_print_version_and_return_zero(tmp_path, capsys):
    for argv in (["--version"], ["-V"]):
        rc, out, err = _run(argv, str(tmp_path), capsys)
        assert rc == 0, (argv, rc, out, err)
        lines = [line.strip() for line in out.splitlines()]
        assert "dmt 0.1.0" in lines, (argv, out, err)


def test_no_args_and_help_print_usage_and_every_verb(tmp_path, capsys):
    verb_entries = [_verb_and_description(e) for e in dmt_cli.verbs()]
    assert verb_entries, "verbs() returned no verbs"
    for argv in ([], ["help"]):
        rc, out, err = _run(argv, str(tmp_path), capsys)
        assert rc == 0, (argv, rc, out, err)
        lines = out.splitlines()
        assert any(line.strip() == USAGE for line in lines), (argv, out)
        for verb, description in verb_entries:
            expected = "  " + verb.ljust(12) + " " + description
            matching = [
                line for line in lines
                if line.rstrip() == expected.rstrip()
                or (
                    line.startswith("  ")
                    and line.split() [:1] == [verb]
                    and line.rstrip().endswith(description)
                )
            ]
            assert matching, (argv, verb, description, out)


def test_unknown_verb_and_unknown_option_return_three(tmp_path, capsys):
    for argv in (["frobnicate"], ["--nope"]):
        rc, out, err = _run(argv, str(tmp_path), capsys)
        assert rc == 3, (argv, rc, out, err)
        assert "dmt: unknown verb" in err, (argv, out, err)
        assert "dmt: unknown verb " + argv[0] in err, (argv, out, err)
        assert USAGE in err, (argv, out, err)