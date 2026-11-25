# hotdocs-criterion: sha256:d75cf90037a58291470e81f21658add6f6ea0f514f72461318e18920a179c974
import dmt_cli


def _verb_tuples():
    result = []
    for entry in dmt_cli.verbs():
        if isinstance(entry, dict):
            result.append((entry["verb"], entry["component"], entry["description"]))
        else:
            seq = tuple(entry)
            result.append((seq[0], seq[1], seq[2]))
    return result


def test_ac_cli_002_version_help_and_unknown(tmp_path, capsys):
    tool_root = str(tmp_path)

    # --version and -V
    for argv in (["--version"], ["-V"]):
        rc = dmt_cli.main(list(argv), tool_root=tool_root)
        captured = capsys.readouterr()
        assert rc == 0, argv
        out_lines = [line.strip() for line in captured.out.splitlines() if line.strip()]
        assert "dmt 0.1.0" in out_lines, (argv, captured.out)

    verbs = _verb_tuples()
    assert verbs, "verbs() returned no verbs"

    # help forms
    for argv in ([], ["help"], ["--help"], ["-h"]):
        rc = dmt_cli.main(list(argv), tool_root=tool_root)
        captured = capsys.readouterr()
        assert rc == 0, argv
        lines = captured.out.splitlines()
        assert any(
            line.strip() == "usage: dmt <verb> [args]" for line in lines
        ), (argv, captured.out)
        for verb, _component, description in verbs:
            matching = [
                line
                for line in lines
                if line.startswith("  ")
                and line.split()
                and line.split()[0] == verb
            ]
            assert matching, (argv, verb, captured.out)
            line = matching[0]
            assert line.startswith("  " + verb.ljust(12)), (argv, verb, line)
            assert line.rstrip().endswith(description), (argv, verb, line)
            assert line[2:].split(None, 1)[1].strip() == description, (
                argv,
                verb,
                line,
            )

    # unknown verb / unknown option
    for argv, token in ((["frobnicate"], "frobnicate"), (["--nope"], "--nope")):
        rc = dmt_cli.main(list(argv), tool_root=tool_root)
        captured = capsys.readouterr()
        assert rc == 3, argv
        assert "dmt: unknown verb" in captured.err, (argv, captured.err)
        assert ("dmt: unknown verb " + token) in captured.err, (argv, captured.err)
        assert "usage: dmt <verb> [args]" in captured.err, (argv, captured.err)