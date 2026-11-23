# hotdocs-criterion: sha256:634597626368360ba8396a2683ea187b100b74b771ed039b1a8dc3a7f271c746
import json
from pathlib import Path

import dmt_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_cli_001_dispatches_verb_to_component_module(tmp_path):
    root = tmp_path / "toolroot"
    root.mkdir()
    compile_log = tmp_path / "compile_calls.log"
    init_log = tmp_path / "init_calls.log"

    compile_src = (
        "import json\n"
        "\n"
        "LOG = " + repr(str(compile_log)) + "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps([list(argv), str(repo_root)]) + '\\n')\n"
        "    return 7\n"
    )
    _write(root / "gen" / "compile-task" / "compile_task.py", compile_src)

    init_src = (
        "import json\n"
        "\n"
        "LOG = " + repr(str(init_log)) + "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps([list(argv), str(repo_root)]) + '\\n')\n"
        "    return None\n"
    )
    _write(root / "gen" / "dmt-init" / "dmt_init" / "__init__.py", init_src)

    compile_rc = dmt_cli.main(["compile", "--x"], tool_root=str(root))
    init_rc = dmt_cli.main(["init", "a"], tool_root=str(root))

    assert compile_rc == 7
    assert init_rc == 0
    assert isinstance(compile_rc, int)
    assert isinstance(init_rc, int)

    lines = [ln for ln in compile_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["compile", "--x"]
    assert Path(recorded_root).resolve() == root.resolve()

    init_lines = [ln for ln in init_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(init_lines) == 1
    init_argv, init_root = json.loads(init_lines[0])
    assert init_argv == ["init", "a"]
    assert Path(init_root).resolve() == root.resolve()