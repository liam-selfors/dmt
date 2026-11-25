# hotdocs-criterion: sha256:aeef935be4bdf3194ca776458098673fe98c8dc18ad6d0d49acde9541351c916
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


def _fake_compile_task_source(loads_path, record_path):
    return (
        "with open(" + repr(str(loads_path)) + ", 'a') as _f:\n"
        "    _f.write(" + repr("loaded\n") + ")\n"
        "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(" + repr(str(record_path)) + ", 'a') as _f:\n"
        "        _f.write(str(repo_root) + " + repr("\n") + ")\n"
        "    return 0\n"
    )


def _other_compile_task_source():
    return (
        "def main(argv, repo_root=None):\n"
        "    return 9\n"
    )


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "root"
    cli_dir = root / "gen" / "dmt-cli"
    cli_dir.mkdir(parents=True)
    src = Path(dmt_cli.__file__).resolve()
    copy_path = cli_dir / "dmt_cli.py"
    shutil.copyfile(str(src), str(copy_path))

    ct_dir = root / "gen" / "compile-task"
    ct_dir.mkdir(parents=True)
    loads = root / "loads.txt"
    record = root / "repo_root_record.txt"
    ct_path = ct_dir / "compile_task.py"
    ct_path.write_text(_fake_compile_task_source(loads, record))

    saved_ct = sys.modules.pop("compile_task", None)
    module_name = "dmt_cli_copy_" + uuid.uuid4().hex
    copied = load_module(str(copy_path), module_name)
    sys.modules.pop("compile_task", None)

    yield {
        "tmp": tmp_path,
        "root": root,
        "module": copied,
        "loads": loads,
        "record": record,
        "ct_path": ct_path,
    }

    sys.modules.pop(module_name, None)
    sys.modules.pop("compile_task", None)
    if saved_ct is not None:
        sys.modules["compile_task"] = saved_ct


def _lines(path):
    if not path.is_file():
        return []
    return [line for line in path.read_text().splitlines() if line.strip()]


def test_default_tool_root_is_copy_root(setup):
    sys.modules.pop("compile_task", None)
    result = setup["module"].main(["compile"])
    assert result == 0
    recorded = _lines(setup["record"])
    assert recorded, "fake compile_task.main was not called"
    assert Path(recorded[-1]).resolve() == setup["root"].resolve()


def test_two_calls_load_module_once(setup):
    sys.modules.pop("compile_task", None)
    root = setup["root"]
    first = setup["module"].main(["compile"], tool_root=str(root))
    second = setup["module"].main(["compile"], tool_root=str(root))
    assert first == 0
    assert second == 0
    assert len(_lines(setup["loads"])) == 1
    assert "compile_task" in sys.modules
    assert (
        Path(sys.modules["compile_task"].__file__).resolve()
        == setup["ct_path"].resolve()
    )


def test_foreign_module_in_sys_modules_is_replaced(setup):
    sys.modules.pop("compile_task", None)
    other_dir = setup["tmp"] / "other"
    other_dir.mkdir()
    other_path = other_dir / "compile_task.py"
    other_path.write_text(_other_compile_task_source())
    load_module(str(other_path), "compile_task")
    assert sys.modules["compile_task"].main(["compile"]) == 9

    root = setup["root"]
    result = setup["module"].main(["compile"], tool_root=str(root))
    assert result == 0
    assert len(_lines(setup["loads"])) == 1
    assert (
        Path(sys.modules["compile_task"].__file__).resolve()
        == setup["ct_path"].resolve()
    )