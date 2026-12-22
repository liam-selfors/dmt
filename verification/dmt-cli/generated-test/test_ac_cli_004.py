# hotdocs-criterion: sha256:989ff81d0f28fdc6d6cebd8b1e542c44f3754b6196224e11e494bcb8d06b2b74
import importlib.util
import shutil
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


@pytest.fixture(autouse=True)
def _restore_compile_task():
    saved = sys.modules.pop("compile_task", None)
    yield
    sys.modules.pop("compile_task", None)
    if saved is not None:
        sys.modules["compile_task"] = saved


def _build_root(tmp_path):
    root = tmp_path / "root"
    cli_dir = root / "gen" / "dmt-cli"
    cli_dir.mkdir(parents=True)
    source = Path(dmt_cli.__file__).resolve()
    copied = cli_dir / "dmt_cli.py"
    shutil.copyfile(str(source), str(copied))

    task_dir = root / "gen" / "compile-task"
    task_dir.mkdir(parents=True)
    loads = root / "loads.txt"
    recorded = root / "repo_root.txt"
    task_source = (
        "LOADS_PATH = " + repr(str(loads)) + "\n"
        "RECORD_PATH = " + repr(str(recorded)) + "\n"
        "with open(LOADS_PATH, 'a') as _fh:\n"
        "    _fh.write('loaded\\n')\n"
        "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(RECORD_PATH, 'w') as fh:\n"
        "        fh.write(str(repo_root))\n"
        "    return 0\n"
    )
    task_file = task_dir / "compile_task.py"
    task_file.write_text(task_source)

    module_name = "dmt_cli_copy_" + uuid.uuid4().hex
    module = load_module(str(copied), module_name)
    return root, module, loads, recorded, task_file


def _load_lines(loads):
    if not loads.exists():
        return []
    return [line for line in loads.read_text().splitlines() if line.strip()]


def test_default_tool_root_is_parent_of_nearest_gen(tmp_path):
    root, module, loads, recorded, task_file = _build_root(tmp_path)
    sys.modules.pop("compile_task", None)

    result = module.main(["compile"])

    assert result == 0
    assert recorded.exists()
    assert Path(recorded.read_text()).resolve() == root.resolve()


def test_two_calls_load_dependency_once(tmp_path):
    root, module, loads, recorded, task_file = _build_root(tmp_path)
    sys.modules.pop("compile_task", None)

    first = module.main(["compile"], tool_root=str(root))
    second = module.main(["compile"], tool_root=str(root))

    assert first == 0
    assert second == 0
    assert len(_load_lines(loads)) == 1
    assert "compile_task" in sys.modules
    assert Path(sys.modules["compile_task"].__file__).resolve() == task_file.resolve()


def test_module_from_other_file_is_replaced(tmp_path):
    root, module, loads, recorded, task_file = _build_root(tmp_path)
    sys.modules.pop("compile_task", None)

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    other_file = other_dir / "compile_task.py"
    other_file.write_text(
        "def main(argv, repo_root=None):\n"
        "    return 9\n"
    )
    load_module(str(other_file), "compile_task")
    assert Path(sys.modules["compile_task"].__file__).resolve() == other_file.resolve()

    result = module.main(["compile"], tool_root=str(root))

    assert result == 0
    assert len(_load_lines(loads)) == 1
    assert Path(sys.modules["compile_task"].__file__).resolve() == task_file.resolve()