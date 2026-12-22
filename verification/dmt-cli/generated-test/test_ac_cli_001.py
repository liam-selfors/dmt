# hotdocs-criterion: sha256:8653fb626c0df60a2c3a8ea9b25c6d6f567f033028735c789ad21bd21e846d77
import json
import os
import sys

import dmt_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_cli_001_dispatches_verb_to_component_main(tmp_path):
    root = tmp_path / "toolroot"
    root.mkdir()
    log_path = tmp_path / "calls.log"

    compile_src = (
        "import json\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps([list(argv), str(repo_root)]) + '\\n')\n"
        "    return 7\n"
    )
    _write(root / "gen" / "compile-task" / "compile_task.py", compile_src)

    init_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root / "gen" / "dmt-init" / "dmt_init" / "__init__.py", init_src)

    saved = {name: sys.modules.get(name) for name in ("compile_task", "dmt_init")}
    root_str = str(root)
    try:
        rc_compile = dmt_cli.main(["compile", "--x"], tool_root=root_str)
        rc_init = dmt_cli.main(["init", "a"], tool_root=root_str)
    finally:
        for name, mod in saved.items():
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod

    assert rc_compile == 7
    assert isinstance(rc_compile, int)
    assert rc_init == 0
    assert isinstance(rc_init, int)

    assert log_path.is_file(), "fake compile_task.main was never called"
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    argv, repo_root = json.loads(lines[0])
    assert argv == ["compile", "--x"]
    assert os.path.realpath(repo_root) == os.path.realpath(root_str)