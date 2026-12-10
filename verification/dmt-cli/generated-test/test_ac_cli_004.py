# hotdocs-criterion: sha256:2367408d627d1cf33d361f6b9244041ce3544964d9d2369c52d650b3a60ec279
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


def _fake_compile_task_source(loads_path, record_path, exit_code):
    return (
        "_LOADS = " + repr(str(loads_path)) + "\n"
        "_RECORD = " + repr(str(record_path)) + "\n"
        "with open(_LOADS, 'a') as _f:\n"
        "    _f.write('loaded' + chr(10))\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(_RECORD, 'w') as f:\n"
        "        f.write(str(repo_root))\n"
        "    return " + repr(exit_code) + "\n"
    )


@pytest.fixture
def setup(tmp_path):
    saved = sys.modules.pop("compile_task", None)
    root = tmp_path / "root"
    (root / "gen" / "dmt-cli").mkdir(parents=True)
    (root / "gen" / "compile-task").mkdir(parents=True)
    copy_path = root / "gen" / "dmt-cli" / "dmt_cli.py"
    shutil.copyfile(str(Path(dmt_cli.__file__).resolve()), str(copy_path))
    loads = root / "loads.txt"
    record = root / "record.txt"
    fake_path = root / "gen" / "compile-task" / "compile_task.py"
    fake_path.write_text(_fake_compile_task_source(loads, record, 0))
    name = "dmt_cli_copy_" + uuid.uuid4().hex
    module = load_module(str(copy_path), name)
    sys.modules.pop("compile_task", None)
    try:
        yield {
            "root": root,
            "module": module,
            "loads": loads,
            "record": record,
            "fake_path": fake_path,
            "tmp": tmp_path,
        }
    finally:
        sys.modules.pop(name, None)
        sys.modules.pop("compile_task", None)
        if saved is not None:
            sys.modules["compile_task"] = saved


def _load_lines(path):
    if not path.is_file():
        return []
    return [line for line in path.read_text().splitlines() if line.strip()]


def test_default_tool_root_is_parent_of_gen(setup):
    sys.modules.pop("compile_task", None)
    rc = setup["module"].main(["compile"])
    assert rc == 0
    recorded = setup["record"].read_text()
    assert Path(recorded).resolve() == setup["root"].resolve()


def test_called_twice_loads_once(setup):
    sys.modules.pop("compile_task", None)
    root = setup["root"]
    rc1 = setup["module"].main(["compile"], tool_root=str(root))
    rc2 = setup["module"].main(["compile"], tool_root=str(root))
    assert rc1 == 0
    assert rc2 == 0
    assert len(_load_lines(setup["loads"])) == 1
    assert "compile_task" in sys.modules
    assert (
        Path(sys.modules["compile_task"].__file__).resolve()
        == setup["fake_path"].resolve()
    )


def test_foreign_module_in_sys_modules_is_replaced(setup):
    sys.modules.pop("compile_task", None)
    root = setup["root"]
    other_dir = setup["tmp"] / "other"
    other_dir.mkdir()
    other_loads = setup["tmp"] / "other_loads.txt"
    other_record = setup["tmp"] / "other_record.txt"
    other_path = other_dir / "compile_task.py"
    other_path.write_text(_fake_compile_task_source(other_loads, other_record, 9))
    load_module(str(other_path), "compile_task")
    assert Path(sys.modules["compile_task"].__file__).resolve() == other_path.resolve()

    rc = setup["module"].main(["compile"], tool_root=str(root))
    assert rc == 0
    assert len(_load_lines(setup["loads"])) == 1
    assert (
        Path(sys.modules["compile_task"].__file__).resolve()
        == setup["fake_path"].resolve()
    )