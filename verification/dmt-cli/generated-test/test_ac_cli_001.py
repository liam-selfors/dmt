# hotdocs-criterion: sha256:ee01e39d0b4881e98d69a78e78d3acc73ba002102462c86a63c9bae3fb9292c7
"""AC-CLI-001: main dispatches a verb to <tool_root>/gen/<slug>/ and returns int(main(...) or 0)."""

import json
import os
import sys
from pathlib import Path

import dmt_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _cleanup_modules(root):
    root_resolved = str(Path(root).resolve())
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            resolved = str(Path(f).resolve())
        except Exception:
            continue
        if resolved.startswith(root_resolved + os.sep):
            sys.modules.pop(name, None)


def test_ac_cli_001_dispatch_returns_module_result_and_passes_argv(tmp_path):
    root = tmp_path / "toolroot"
    root.mkdir()
    log_path = tmp_path / "calls.log"

    compile_src = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps({'argv': list(argv), 'repo_root': str(repo_root)}) + '\\n')\n"
        "    return 7\n"
    )
    _write(root / "gen" / "compile-task" / "compile_task.py", compile_src)

    init_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root / "gen" / "dmt-init" / "dmt_init" / "__init__.py", init_src)

    root_str = str(root)
    try:
        rc_compile = dmt_cli.main(["compile", "--x"], tool_root=root_str)
        rc_init = dmt_cli.main(["init", "a"], tool_root=root_str)
    finally:
        _cleanup_modules(root)

    assert rc_compile == 7
    assert rc_init == 0
    assert isinstance(rc_compile, int)
    assert isinstance(rc_init, int)

    assert log_path.is_file(), "fake compile_task.main was not called"
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["argv"] == ["compile", "--x"]
    assert Path(record["repo_root"]).resolve() == Path(root_str).resolve()