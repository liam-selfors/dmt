# hotdocs-criterion: sha256:2553c0042761a8711020cc017121e3f7d693ee3c520c4b9073a19176f67d5b3b
import ast
import os
import sys

import dmt_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_cli_001_dispatches_verb_to_component_main(tmp_path, monkeypatch):
    root = tmp_path / "toolroot"
    root.mkdir()
    log_path = tmp_path / "calls.log"

    compile_src = (
        "def main(argv, repo_root=None):\n"
        "    with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "        fh.write(repr((list(argv), str(repo_root))) + '\\n')\n"
        "    return 7\n"
    )
    _write(root / "gen" / "compile-task" / "compile_task.py", compile_src)

    init_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root / "gen" / "dmt-init" / "dmt_init" / "__init__.py", init_src)

    # Ensure no previously loaded copies of these module names interfere,
    # and restore sys.modules afterwards.
    for name in ("compile_task", "dmt_init"):
        monkeypatch.delitem(sys.modules, name, raising=False)

    root_str = str(root)

    rc_compile = dmt_cli.main(["compile", "--x"], tool_root=root_str)
    rc_init = dmt_cli.main(["init", "a"], tool_root=root_str)

    assert rc_compile == 7
    assert rc_init == 0
    assert isinstance(rc_compile, int)
    assert isinstance(rc_init, int)

    assert log_path.is_file()
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = ast.literal_eval(lines[0])
    assert recorded_argv == ["compile", "--x"]
    assert os.path.realpath(recorded_root) == os.path.realpath(root_str)