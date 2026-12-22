# hotdocs-criterion: sha256:f7320b30caca2fd1519fb70dcb5d35de819a5986b8726111a1620632d5b25ea1
"""AC-CLI-001: main dispatches verbs to <tool_root>/gen/<slug>/ modules.

Covers: R-CLI-001
"""

import json
import os
import sys
from pathlib import Path

import dmt_cli


FAKE_MODULE_NAMES = ("compile_task", "dmt_init", "export_task")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_tool_root(root, log_path):
    compile_src = (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps({'argv': list(argv), 'repo_root': str(repo_root)}) + '\\n')\n"
        "    return " + repr(7) + "\n"
    )
    _write(root / "gen" / "compile-task" / "compile_task.py", compile_src)

    init_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root / "gen" / "dmt-init" / "dmt_init" / "__init__.py", init_src)

    export_src = (
        "def main(argv, repo_root=None):\n"
        "    return " + repr(5) + "\n"
    )
    _write(root / "gen" / "export-task" / "export_task.py", export_src)


def _read_log(log_path):
    if not log_path.is_file():
        return []
    lines = log_path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _same_path(a, b):
    return os.path.realpath(str(a)) == os.path.realpath(str(b))


def test_ac_cli_001_dispatches_verbs_to_component_modules(tmp_path):
    root = tmp_path / "toolroot"
    root.mkdir()
    log_path = tmp_path / "calls.log"
    _build_tool_root(root, log_path)

    saved = {name: sys.modules.pop(name) for name in FAKE_MODULE_NAMES if name in sys.modules}
    try:
        compile_rc = dmt_cli.main(["compile", "--x"], tool_root=str(root))
        init_rc = dmt_cli.main(["init", "a"], tool_root=str(root))

        assert compile_rc == 7
        assert init_rc == 0
        assert isinstance(compile_rc, int)
        assert isinstance(init_rc, int)

        calls = _read_log(log_path)
        assert len(calls) == 1, calls
        assert calls[0]["argv"] == ["compile", "--x"]
        assert _same_path(calls[0]["repo_root"], root)

        export_rc = dmt_cli.main(["export", "fastapi"], tool_root=str(root))
        assert export_rc == 5
        assert isinstance(export_rc, int)
    finally:
        for name in FAKE_MODULE_NAMES:
            mod = sys.modules.get(name)
            mod_file = getattr(mod, "__file__", None) if mod is not None else None
            if mod_file and Path(mod_file).resolve().is_relative_to(root.resolve()):
                del sys.modules[name]
        for name, mod in saved.items():
            sys.modules.setdefault(name, mod)