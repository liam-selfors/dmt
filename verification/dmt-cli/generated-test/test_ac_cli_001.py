import json
import os

import dmt_cli


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_main_dispatches_verb_to_component_module_and_returns_its_code(tmp_path):
    root = tmp_path / "toolroot"
    root.mkdir()
    log_path = tmp_path / "calls.jsonl"

    compile_src = (
        "import json\n"
        "\n"
        "LOG_PATH = %r\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps({'argv': list(argv), 'repo_root': str(repo_root)}) + '\\n')\n"
        "    return 7\n"
    ) % str(log_path)
    _write(str(root / "gen" / "compile-task" / "compile_task.py"), compile_src)

    init_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(str(root / "gen" / "dmt-init" / "dmt_init" / "__init__.py"), init_src)

    rc_compile = dmt_cli.main(["compile", "--x"], tool_root=str(root))
    rc_init = dmt_cli.main(["init", "a"], tool_root=str(root))

    assert rc_compile == 7
    assert isinstance(rc_compile, int)
    assert rc_init == 0
    assert isinstance(rc_init, int)

    assert log_path.exists(), "fake compile_task.main was never invoked"
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["argv"] == ["compile", "--x"]
    assert os.path.realpath(record["repo_root"]) == os.path.realpath(str(root))