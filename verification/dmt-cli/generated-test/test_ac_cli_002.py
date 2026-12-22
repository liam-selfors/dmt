# hotdocs-criterion: sha256:9393f257832bc4da3b68fc0279fde88df0fde9501d213c06c0877d3e9abfd658
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import dmt_cli


COPY_MODULE_NAME = "dmt_cli_ac_cli_002_copy"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _verb_parts(entry):
    if isinstance(entry, dict):
        return entry["verb"], entry["description"]
    if isinstance(entry, (tuple, list)):
        return entry[0], entry[2]
    return getattr(entry, "verb"), getattr(entry, "description")


def _make_copy(tmp_path):
    src = Path(dmt_cli.__file__).resolve()
    dest_dir = tmp_path / "gen" / "dmt-cli"
    dest_dir.mkdir(parents=True)
    dest = dest_dir / "dmt_cli.py"
    shutil.copyfile(str(src), str(dest))
    pyproject = (
        "[project]\n"
        + "name = " + '"' + "biform-dmt" + '"' + "\n"
        + "version = " + '"' + "9.9.9a1" + '"' + "\n"
    )
    (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    return dest


def test_ac_cli_002_version_help_and_unknown_verb(tmp_path, capsys):
    dest = _make_copy(tmp_path)
    previous = sys.modules.get(COPY_MODULE_NAME)
    try:
        copy = load_module(str(dest), COPY_MODULE_NAME)
        tool_root = str(tmp_path)

        verb_entries = [_verb_parts(v) for v in copy.verbs()]
        assert verb_entries, "verbs() returned no verbs"

        # --version and -V
        for argv in (["--version"], ["-V"]):
            capsys.readouterr()
            rc = copy.main(list(argv), tool_root=tool_root)
            out, err = capsys.readouterr()
            assert rc == 0, (argv, rc, out, err)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            assert "dmt 9.9.9a1" in lines, (argv, out, err)

        # help forms
        for argv in ([], ["help"], ["--help"], ["-h"]):
            capsys.readouterr()
            rc = copy.main(list(argv), tool_root=tool_root)
            out, err = capsys.readouterr()
            assert rc == 0, (argv, rc, out, err)
            lines = out.splitlines()
            assert any(
                ln.strip() == "usage: dmt <verb> [args]" for ln in lines
            ), (argv, out)
            for verb, description in verb_entries:
                matching = [
                    ln
                    for ln in lines
                    if ln.startswith("  ")
                    and ln.split(None, 1) == [verb, description]
                ]
                assert matching, (argv, verb, description, out)
                line = matching[0]
                assert line[2:].startswith(verb.ljust(12)), (argv, line)

        # unknown verb / option
        for argv, bad in ((["frobnicate"], "frobnicate"), (["--nope"], "--nope")):
            capsys.readouterr()
            rc = copy.main(list(argv), tool_root=tool_root)
            out, err = capsys.readouterr()
            assert rc == 3, (argv, rc, out, err)
            assert "dmt: unknown verb" in err, (argv, out, err)
            assert ("dmt: unknown verb " + bad) in err, (argv, err)
            assert "usage: dmt <verb> [args]" in err, (argv, err)
    finally:
        if previous is None:
            sys.modules.pop(COPY_MODULE_NAME, None)
        else:
            sys.modules[COPY_MODULE_NAME] = previous


def test_ac_cli_002_release_version_not_in_code():
    text = Path(dmt_cli.__file__).resolve().read_text(encoding="utf-8")
    pattern = re.compile(r"\d+\.\d+\.\d+(a|b|rc)\d+")
    match = pattern.search(text)
    assert match is None, "release version literal found: " + repr(
        match.group(0) if match else None
    )