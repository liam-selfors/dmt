# hotdocs-criterion: sha256:1e408f6ac202aa9c2ead1518974820c956521105725f389b3bd10d57c514c7a8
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


def _copy_component(root):
    src = Path(dmt_cli.__file__).resolve()
    dest_dir = root / "gen" / "dmt-cli"
    dest_dir.mkdir(parents=True, exist_ok=True)
    if src.name == "__init__.py":
        pkg_dest = dest_dir / "dmt_cli"
        shutil.copytree(
            src.parent, pkg_dest, ignore=shutil.ignore_patterns("__pycache__")
        )
        return pkg_dest / "__init__.py"
    dest = dest_dir / "dmt_cli.py"
    shutil.copyfile(src, dest)
    return dest


def _write_compile_task(root):
    task_dir = root / "gen" / "compile-task"
    task_dir.mkdir(parents=True, exist_ok=True)
    loads = root / "loads.txt"
    record = root / "repo_root.txt"
    source = (
        "from pathlib import Path\n"
        "\n"
        "with open(" + repr(str(loads)) + ", 'a') as _f:\n"
        "    _f.write('loaded\\n')\n"
        "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    Path(" + repr(str(record)) + ").write_text(str(repo_root))\n"
        "    return 0\n"
    )
    path = task_dir / "compile_task.py"
    path.write_text(source)
    return path


def _write_other_compile_task(other_dir):
    other_dir.mkdir(parents=True, exist_ok=True)
    source = (
        "def main(argv, repo_root=None):\n"
        "    return 9\n"
    )
    path = other_dir / "compile_task.py"
    path.write_text(source)
    return path


def _load_lines(root):
    loads = root / "loads.txt"
    if not loads.is_file():
        return []
    return [line for line in loads.read_text().splitlines() if line.strip()]


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    copied_path = _copy_component(root)
    task_path = _write_compile_task(root)
    saved_task = sys.modules.pop("compile_task", None)
    module_name = "dmt_cli_copy_" + uuid.uuid4().hex
    copied = load_module(str(copied_path), module_name)
    try:
        yield root, copied, task_path, tmp_path
    finally:
        sys.modules.pop(module_name, None)
        sys.modules.pop("compile_task", None)
        if saved_task is not None:
            sys.modules["compile_task"] = saved_task


def test_default_tool_root_is_parent_of_gen(setup):
    root, copied, task_path, tmp_path = setup
    sys.modules.pop("compile_task", None)

    result = copied.main(["compile"])

    assert result == 0
    record = root / "repo_root.txt"
    assert record.is_file()
    assert Path(record.read_text()).resolve() == root.resolve()


def test_second_call_reuses_loaded_module(setup):
    root, copied, task_path, tmp_path = setup
    sys.modules.pop("compile_task", None)

    first = copied.main(["compile"], tool_root=str(root))
    second = copied.main(["compile"], tool_root=str(root))

    assert first == 0
    assert second == 0
    assert len(_load_lines(root)) == 1
    assert "compile_task" in sys.modules
    assert (
        Path(sys.modules["compile_task"].__file__).resolve() == task_path.resolve()
    )


def test_module_from_different_file_is_replaced(setup):
    root, copied, task_path, tmp_path = setup
    sys.modules.pop("compile_task", None)

    other_path = _write_other_compile_task(tmp_path / "other")
    other = load_module(str(other_path), "compile_task")
    assert sys.modules["compile_task"] is other

    result = copied.main(["compile"], tool_root=str(root))

    assert result == 0
    assert len(_load_lines(root)) == 1
    assert "compile_task" in sys.modules
    assert (
        Path(sys.modules["compile_task"].__file__).resolve() == task_path.resolve()
    )