# hotdocs-criterion: sha256:ee01e39d0b4881e98d69a78e78d3acc73ba002102462c86a63c9bae3fb9292c7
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
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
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
    try:
        rc_compile = dmt_cli.main(["compile", "--x"], tool_root=str(root))
        rc_init = dmt_cli.main(["init", "a"], tool_root=str(root))
    finally:
        for name, mod in saved.items():
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod

    assert rc_compile == 7
    assert rc_init == 0
    assert isinstance(rc_init, int)

    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["compile", "--x"]
    assert os.path.realpath(recorded_root) == os.path.realpath(str(root))