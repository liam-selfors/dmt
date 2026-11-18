# hotdocs-criterion: sha256:ff4b730d4a2976cdbfd9faf3f10b30f73aba721560345c6640090df8106f63f9
import json
import os
from pathlib import Path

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

    compile_rc = dmt_cli.main(["compile", "--x"], tool_root=str(root))
    init_rc = dmt_cli.main(["init", "a"], tool_root=str(root))

    assert compile_rc == 7
    assert init_rc == 0
    assert isinstance(compile_rc, int)
    assert isinstance(init_rc, int)

    assert log_path.is_file(), "fake compile-task main was never called"
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["compile", "--x"]
    assert os.path.realpath(recorded_root) == os.path.realpath(str(root))