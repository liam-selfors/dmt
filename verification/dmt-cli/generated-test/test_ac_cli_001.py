# hotdocs-criterion: sha256:e35a9507fa861df04bc0501fa5bb7ce65358426d43baeaf46417506a4633e94e
import json
import os
from pathlib import Path

import dmt_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_cli_001_dispatches_verb_to_component_module(tmp_path):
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
        "        fh.write(json.dumps({'module': 'compile_task', 'argv': list(argv), 'repo_root': str(repo_root)}) + '\\n')\n"
        "    return 7\n"
    )
    _write(root / "gen" / "compile-task" / "compile_task.py", compile_src)

    init_src = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps({'module': 'dmt_init', 'argv': list(argv), 'repo_root': str(repo_root)}) + '\\n')\n"
        "    return None\n"
    )
    _write(root / "gen" / "dmt-init" / "dmt_init" / "__init__.py", init_src)

    rc_compile = dmt_cli.main(["compile", "--x"], tool_root=str(root))
    rc_init = dmt_cli.main(["init", "a"], tool_root=str(root))

    assert rc_compile == 7
    assert isinstance(rc_compile, int)
    assert rc_init == 0
    assert isinstance(rc_init, int)

    assert log_path.is_file(), "fake compile_task.main was never called"
    records = [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    compile_calls = [r for r in records if r["module"] == "compile_task"]
    assert len(compile_calls) == 1
    call = compile_calls[0]
    assert call["argv"] == ["compile", "--x"]
    assert os.path.realpath(call["repo_root"]) == os.path.realpath(str(root))
    assert Path(call["repo_root"]).resolve() == root.resolve()