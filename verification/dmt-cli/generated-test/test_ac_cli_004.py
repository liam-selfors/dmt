# hotdocs-criterion: sha256:2367408d627d1cf33d361f6b9244041ce3544964d9d2369c52d650b3a60ec279
"""AC-CLI-004: dmt main loads the verb's component module by file path from
<tool_root>/gen/<slug>/, sharing one copy via sys.modules (R-CLI-001)."""

import importlib.util
import sys
import uuid
from pathlib import Path

import pytest

import dmt_cli


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def clean_modules():
    saved = sys.modules.get("compile_task")
    added = []
    sys.modules.pop("compile_task", None)
    yield added
    sys.modules.pop("compile_task", None)
    if saved is not None:
        sys.modules["compile_task"] = saved
    for name in added:
        sys.modules.pop(name, None)


def build_root(root, added):
    root = Path(root)
    cli_dir = root / "gen" / "dmt-cli"
    cli_dir.mkdir(parents=True)
    copied = cli_dir / "dmt_cli.py"
    copied.write_bytes(Path(dmt_cli.__file__).read_bytes())

    ct_dir = root / "gen" / "compile-task"
    ct_dir.mkdir(parents=True)
    loads = root / "loads.txt"
    recorded = root / "repo_root.txt"
    source = (
        "with open(" + repr(str(loads)) + ", 'a') as _f:\n"
        "    _f.write('loaded' + chr(10))\n"
        "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(" + repr(str(recorded)) + ", 'a') as f:\n"
        "        f.write(str(repo_root) + chr(10))\n"
        "    return 0\n"
    )
    (ct_dir / "compile_task.py").write_text(source)

    name = "dmt_cli_copy_" + uuid.uuid4().hex
    added.append(name)
    module = load_module(str(copied), name)
    return module, loads, recorded, ct_dir / "compile_task.py"


def read_lines(path):
    path = Path(path)
    if not path.exists():
        return []
    return [line for line in path.read_text().splitlines() if line != ""]


def test_default_tool_root_is_root(tmp_path, clean_modules):
    root = tmp_path / "root"
    root.mkdir()
    module, loads, recorded, _ = build_root(root, clean_modules)
    sys.modules.pop("compile_task", None)

    result = module.main(["compile"])

    assert result == 0
    lines = read_lines(recorded)
    assert len(lines) == 1
    assert Path(lines[0]).resolve() == root.resolve()


def test_called_twice_loads_once(tmp_path, clean_modules):
    root = tmp_path / "root"
    root.mkdir()
    module, loads, recorded, ct_file = build_root(root, clean_modules)
    sys.modules.pop("compile_task", None)

    first = module.main(["compile"], tool_root=str(root))
    second = module.main(["compile"], tool_root=str(root))

    assert first == 0
    assert second == 0
    assert len(read_lines(loads)) == 1
    assert "compile_task" in sys.modules
    assert Path(sys.modules["compile_task"].__file__).resolve() == ct_file.resolve()


def test_foreign_module_under_same_name_is_replaced(tmp_path, clean_modules):
    root = tmp_path / "root"
    root.mkdir()
    module, loads, recorded, ct_file = build_root(root, clean_modules)
    sys.modules.pop("compile_task", None)

    other = tmp_path / "other"
    other.mkdir()
    other_file = other / "compile_task.py"
    other_file.write_text(
        "def main(argv, repo_root=None):\n"
        "    return 9\n"
    )
    load_module(str(other_file), "compile_task")
    assert Path(sys.modules["compile_task"].__file__).resolve() == other_file.resolve()

    result = module.main(["compile"], tool_root=str(root))

    assert result == 0
    assert len(read_lines(loads)) == 1
    assert Path(sys.modules["compile_task"].__file__).resolve() == ct_file.resolve()