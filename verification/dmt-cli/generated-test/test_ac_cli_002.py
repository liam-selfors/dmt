# hotdocs-criterion: sha256:14e6ab0e434c581e6c37cecbe3e536f1313f39c286ad860e5aba9dac0e7dc783
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest

import dmt_cli


MODULE_NAME = "dmt_cli"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def write_pyproject(root, version):
    text = (
        "[project]\n"
        + "name = " + '"biform-dmt"' + "\n"
        + "version = " + '"' + version + '"' + "\n"
    )
    (root / "pyproject.toml").write_text(text, encoding="utf-8")


@pytest.fixture
def copied_cli(tmp_path):
    original = Path(dmt_cli.__file__).resolve()
    target_dir = tmp_path / "gen" / "dmt-cli"
    target_dir.mkdir(parents=True)
    if original.name == "__init__.py":
        dest_pkg = target_dir / MODULE_NAME
        shutil.copytree(str(original.parent), str(dest_pkg),
                        ignore=shutil.ignore_patterns("__pycache__"))
        dest = dest_pkg / "__init__.py"
    else:
        dest = target_dir / (MODULE_NAME + ".py")
        shutil.copyfile(str(original), str(dest))
    write_pyproject(tmp_path, "9.9.9a1")

    saved = sys.modules.get(MODULE_NAME)
    try:
        module = load_module(str(dest), MODULE_NAME)
        yield module, tmp_path
    finally:
        if saved is not None:
            sys.modules[MODULE_NAME] = saved
        else:
            sys.modules.pop(MODULE_NAME, None)


def _lines(text):
    return [line.rstrip() for line in text.splitlines()]


def test_ac_cli_002_version_help_and_unknown(copied_cli, capsys):
    module, root = copied_cli

    # --version and -V
    for argv in (["--version"], ["-V"]):
        rc = module.main(list(argv))
        out, err = capsys.readouterr()
        assert rc == 0, (argv, rc, out, err)
        assert "dmt 9.9.9a1" in _lines(out), (argv, out, err)

    # help forms
    verb_list = list(module.verbs())
    assert verb_list, "verbs() returned no verbs"
    for argv in ([], ["help"], ["--help"], ["-h"]):
        rc = module.main(list(argv))
        out, err = capsys.readouterr()
        assert rc == 0, (argv, rc, out, err)
        lines = _lines(out)
        assert any(l.strip().startswith("usage: dmt <verb> [args]") for l in lines), (argv, out)
        for entry in verb_list:
            verb = entry[0]
            description = entry[2]
            matching = [
                l for l in lines
                if l.startswith("  ") and l.split() and l.split()[0] == verb
                and description in l
            ]
            assert matching, (argv, verb, description, out)

    # unknown verb / option
    for argv in (["frobnicate"], ["--nope"]):
        rc = module.main(list(argv))
        out, err = capsys.readouterr()
        assert rc == 3, (argv, rc, out, err)
        assert "dmt: unknown verb" in err, (argv, out, err)
        assert ("dmt: unknown verb " + argv[0]) in err, (argv, err)
        assert "usage: dmt <verb> [args]" in err, (argv, err)


def test_ac_cli_002_version_is_kept_after_first_call(copied_cli, capsys):
    module, root = copied_cli

    rc = module.main(["--version"])
    out, err = capsys.readouterr()
    assert rc == 0, (rc, out, err)
    assert "dmt 9.9.9a1" in _lines(out), (out, err)

    write_pyproject(root, "9.9.9a2")

    rc = module.main(["--version"])
    out, err = capsys.readouterr()
    assert rc == 0, (rc, out, err)
    assert "dmt 9.9.9a1" in _lines(out), (out, err)
    assert "9.9.9a2" not in out


def test_ac_cli_002_no_release_version_in_code():
    text = Path(dmt_cli.__file__).resolve().read_text(encoding="utf-8")
    match = re.search(r"\d+\.\d+\.\d+(a|b|rc)\d+", text)
    assert match is None, match.group(0) if match else None