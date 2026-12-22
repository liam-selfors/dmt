# hotdocs-criterion: sha256:300aa754739ef7b271239e89a66629d0242c047cbf1f4f90f40aa17dd29f83c4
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


FAKE_COMPILE_TASK_TEMPLATE_HEAD = (
    "import os\n"
    "\n"
)

FAKE_COMPILE_TASK_TEMPLATE_BODY = (
    "with open(os.path.join(_ROOT, 'loads.txt'), 'a') as _f:\n"
    "    _f.write('load' + chr(10))\n"
    "\n"
    "\n"
    "def main(argv, repo_root=None):\n"
    "    with open(os.path.join(_ROOT, 'repo_root.txt'), 'a') as _f:\n"
    "        _f.write(str(repo_root) + chr(10))\n"
    "    return 0\n"
)


def build_root(root):
    root = Path(root)
    cli_dir = root / "gen" / "dmt-cli"
    cli_dir.mkdir(parents=True)
    src = Path(dmt_cli.__file__).resolve()
    (cli_dir / "dmt_cli.py").write_bytes(src.read_bytes())

    ct_dir = root / "gen" / "compile-task"
    ct_dir.mkdir(parents=True)
    source = (
        FAKE_COMPILE_TASK_TEMPLATE_HEAD
        + "_ROOT = " + repr(str(root)) + "\n"
        + FAKE_COMPILE_TASK_TEMPLATE_BODY
    )
    (ct_dir / "compile_task.py").write_text(source)

    module_name = "dmt_cli_copy_" + uuid.uuid4().hex
    module = load_module(str(cli_dir / "dmt_cli.py"), module_name)
    return module, module_name


def read_lines(path):
    path = Path(path)
    if not path.exists():
        return []
    return [line for line in path.read_text().splitlines() if line != ""]


@pytest.fixture
def clean_modules():
    saved = sys.modules.pop("compile_task", None)
    added = []
    yield added
    sys.modules.pop("compile_task", None)
    for name in added:
        sys.modules.pop(name, None)
    if saved is not None:
        sys.modules["compile_task"] = saved


def test_default_tool_root_is_parent_of_gen(tmp_path, clean_modules):
    root = tmp_path / "root"
    root.mkdir()
    module, name = build_root(root)
    clean_modules.append(name)
    sys.modules.pop("compile_task", None)

    result = module.main(["compile"])

    assert result == 0
    recorded = read_lines(root / "repo_root.txt")
    assert len(recorded) == 1
    assert Path(recorded[0]).resolve() == root.resolve()


def test_loaded_once_across_two_calls(tmp_path, clean_modules):
    root = tmp_path / "root"
    root.mkdir()
    module, name = build_root(root)
    clean_modules.append(name)
    sys.modules.pop("compile_task", None)

    assert module.main(["compile"], tool_root=str(root)) == 0
    assert module.main(["compile"], tool_root=str(root)) == 0

    assert len(read_lines(root / "loads.txt")) == 1
    loaded = sys.modules["compile_task"]
    expected = (root / "gen" / "compile-task" / "compile_task.py").resolve()
    assert Path(loaded.__file__).resolve() == expected


def test_foreign_module_in_sys_modules_is_replaced(tmp_path, clean_modules):
    root = tmp_path / "root"
    root.mkdir()
    module, name = build_root(root)
    clean_modules.append(name)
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
    assert len(read_lines(root / "loads.txt")) == 1
    loaded = sys.modules["compile_task"]
    expected = (root / "gen" / "compile-task" / "compile_task.py").resolve()
    assert Path(loaded.__file__).resolve() == expected