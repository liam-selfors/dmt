# hotdocs-criterion: sha256:84d3dcbb31d1db1d5b4ffa0c390c07fbd172ceae03a198ad264c53022773be16
import json
import os

import dmt_cli


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_ac_cli_001_dispatches_verb_to_component_main(tmp_path):
    root = str(tmp_path / "toolroot")
    os.makedirs(root, exist_ok=True)
    log_path = str(tmp_path / "calls.log")

    compile_src = (
        "import json\n"
        "\n"
        "LOG = " + repr(log_path) + "\n"
        "\n"
        "def main(argv, *, repo_root=None):\n"
        "    with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps([list(argv), str(repo_root)]) + '\\n')\n"
        "    return 7\n"
    )
    _write(os.path.join(root, "gen", "compile-task", "compile_task.py"), compile_src)

    init_src = (
        "def main(argv, *, repo_root=None):\n"
        "    return None\n"
    )
    _write(os.path.join(root, "gen", "dmt-init", "dmt_init", "__init__.py"), init_src)

    rc_compile = dmt_cli.main(["compile", "--x"], tool_root=root)
    rc_init = dmt_cli.main(["init", "a"], tool_root=root)

    assert rc_compile == 7
    assert rc_init == 0

    with open(log_path, "r", encoding="utf-8") as fh:
        lines = [line for line in fh.read().splitlines() if line.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["compile", "--x"]
    assert os.path.realpath(recorded_root) == os.path.realpath(root)