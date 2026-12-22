# hotdocs-criterion: sha256:0325d5e70a0f90ebd97bdcf20a1d827f429e8d77cae154bb55e36f1774558aae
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


def _compile_task_source(root):
    root_text = str(root)
    return (
        "from pathlib import Path\n"
        "_ROOT = Path(" + repr(root_text) + ")\n"
        "with open(_ROOT / " + repr("loads.txt") + ", " + repr("a") + ") as _f:\n"
        "    _f.write(" + repr("load\n") + ")\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(_ROOT / " + repr("repo_roots.txt") + ", " + repr("a") + ") as f:\n"
        "        f.write(str(repo_root) + " + repr("\n") + ")\n"
        "    return 0\n"
    )


def _other_source():
    return (
        "def main(argv, repo_root=None):\n"
        "    return 9\n"
    )


@pytest.fixture
def env(tmp_path):
    saved = sys.modules.pop("compile_task", None)
    root = tmp_path / "root"
    cli_dir = root / "gen" / "dmt-cli"
    cli_dir.mkdir(parents=True)
    copy_path = cli_dir / "dmt_cli.py"
    shutil.copyfile(Path(dmt_cli.__file__), copy_path)

    ct_dir = root / "gen" / "compile-task"
    ct_dir.mkdir(parents=True)
    ct_path = ct_dir / "compile_task.py"
    ct_path.write_text(_compile_task_source(root))

    name = "dmt_cli_ac_cli_004_" + uuid.uuid4().hex
    module = load_module(copy_path, name)
    sys.modules.pop("compile_task", None)
    try:
        yield root, module, ct_path, tmp_path
    finally:
        sys.modules.pop(name, None)
        sys.modules.pop("compile_task", None)
        if saved is not None:
            sys.modules["compile_task"] = saved


def _load_lines(root):
    path = root / "loads.txt"
    if not path.is_file():
        return []
    return [line for line in path.read_text().splitlines() if line.strip()]


def _recorded_roots(root):
    path = root / "repo_roots.txt"
    if not path.is_file():
        return []
    return [line for line in path.read_text().splitlines() if line.strip()]


def test_default_tool_root_is_parent_of_gen(env):
    root, module, ct_path, _ = env
    sys.modules.pop("compile_task", None)
    result = module.main(["compile"])
    assert result == 0
    recorded = _recorded_roots(root)
    assert len(recorded) == 1
    assert Path(recorded[0]).resolve() == root.resolve()


def test_two_calls_load_compile_task_once(env):
    root, module, ct_path, _ = env
    sys.modules.pop("compile_task", None)
    assert module.main(["compile"], tool_root=str(root)) == 0
    assert module.main(["compile"], tool_root=str(root)) == 0
    assert len(_load_lines(root)) == 1
    assert "compile_task" in sys.modules
    assert Path(sys.modules["compile_task"].__file__).resolve() == ct_path.resolve()


def test_module_from_other_file_is_not_reused(env):
    root, module, ct_path, tmp_path = env
    sys.modules.pop("compile_task", None)
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    other_path = other_dir / "compile_task.py"
    other_path.write_text(_other_source())
    other = load_module(other_path, "compile_task")
    assert sys.modules["compile_task"] is other

    result = module.main(["compile"], tool_root=str(root))
    assert result == 0
    assert len(_load_lines(root)) == 1
    assert Path(sys.modules["compile_task"].__file__).resolve() == ct_path.resolve()