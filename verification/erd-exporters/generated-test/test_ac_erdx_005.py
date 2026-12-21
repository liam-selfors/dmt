# hotdocs-criterion: sha256:d75e11fad6406fb806505b4e284d5e14812af08539e22a55c51f9ddc7e069507
import importlib.util
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import pytest

import erd_exporters


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


NODE_ID = "entity.shop.customer"


def make_graph():
    return {
        "nodes": [
            {
                "id": NODE_ID,
                "name": "customer",
                "schema": "core",
                "database": None,
                "package": "shop",
                "resource_type": "entity",
                "relation_key": "core.customer",
                "subject_area": "sales",
                "tags": [],
                "owner": None,
                "description": "",
                "columns": [
                    {
                        "name": "id",
                        "type": "bigint",
                        "nullable": False,
                        "pk": True,
                        "fk": False,
                        "unique": False,
                        "description": "",
                        "classification": None,
                    },
                    {
                        "name": "email",
                        "type": "varchar",
                        "nullable": True,
                        "pk": False,
                        "fk": False,
                        "unique": False,
                        "description": "",
                        "classification": None,
                    },
                ],
                "change": None,
                "dbt": {"sources": [], "models": []},
            }
        ],
        "edges": [],
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def make_layout():
    return {
        "direction": "LR",
        "column_mode": "keys",
        "positions": {NODE_ID: {"x": 0, "y": 0, "w": 240, "h": 54, "layer": 0}},
        "routes": {},
        "width": 240,
        "height": 54,
    }


def write_fake_layout(repo, log_path):
    d = repo / "gen" / "erd-layout"
    d.mkdir(parents=True)
    src = (
        "def layout(graph, *, column_mode=\"keys\", direction=\"LR\"):\n"
        "    with open(" + repr(str(log_path)) + ", \"a\") as fh:\n"
        "        fh.write(column_mode + \"\\n\")\n"
        "    return " + repr(make_layout()) + "\n"
        "\n"
        "\n"
        "def node_size(node, column_mode):\n"
        "    return (240, 54)\n"
    )
    (d / "erd_layout.py").write_text(src)


def read_lines(path):
    if not path.exists():
        return []
    return [line for line in path.read_text().splitlines() if line != ""]


def svg_width(svg):
    first = svg.split("\n", 1)[0]
    m = re.search(r'\bwidth="([^"]*)"', first)
    assert m is not None, first
    return m.group(1)


@pytest.fixture
def saved_erd_layout_module():
    had = "erd_layout" in sys.modules
    prev = sys.modules.get("erd_layout")
    yield
    if had:
        sys.modules["erd_layout"] = prev
    else:
        sys.modules.pop("erd_layout", None)


def test_ac_erdx_005_layout_loading(tmp_path, saved_erd_layout_module):
    repo = tmp_path / "repo"
    repo.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()
    log_path = repo / "calls.txt"
    write_fake_layout(repo, log_path)
    graph = make_graph()

    svg = erd_exporters.export(graph, "svg", column_mode="keys", repo_root=str(repo))
    assert isinstance(svg, str)
    assert read_lines(log_path) == ["keys"]
    assert svg_width(svg) == "280"

    before = log_path.read_text() if log_path.exists() else None

    svg2 = erd_exporters.export(graph, "svg", layout=make_layout(), repo_root=str(repo))
    mermaid = erd_exporters.export(graph, "mermaid", repo_root=str(empty))

    after = log_path.read_text() if log_path.exists() else None
    assert after == before
    assert isinstance(svg2, str)
    assert isinstance(mermaid, str)


def test_ac_erdx_005_missing_layout_raises_import_error():
    isolated = Path(tempfile.mkdtemp())
    empty = Path(tempfile.mkdtemp())
    try:
        assert not any(p.name == "gen" for p in isolated.resolve().parents)
        assert not any(p.name == "gen" for p in empty.resolve().parents)
        src = Path(erd_exporters.__file__).resolve()
        dest = isolated / "erd_exporters.py"
        shutil.copyfile(str(src), str(dest))

        module_name = "erd_exporters_isolated_copy"
        had_layout = "erd_layout" in sys.modules
        prev_layout = sys.modules.get("erd_layout")
        try:
            module = load_module(str(dest), module_name)
            outcome = {}

            def run():
                try:
                    outcome["value"] = module.export(make_graph(), "svg", repo_root=str(empty))
                except BaseException as exc:  # noqa: BLE001
                    outcome["exc"] = exc

            t = threading.Thread(target=run, daemon=True)
            t.start()
            t.join(10)
            assert not t.is_alive(), "export did not finish within 10 seconds"
            assert "exc" in outcome, "export did not raise"
            exc = outcome["exc"]
            assert isinstance(exc, ImportError), repr(exc)
            assert "erd-layout" in str(exc)
        finally:
            sys.modules.pop(module_name, None)
            if had_layout:
                sys.modules["erd_layout"] = prev_layout
            else:
                sys.modules.pop("erd_layout", None)
    finally:
        shutil.rmtree(str(isolated), ignore_errors=True)
        shutil.rmtree(str(empty), ignore_errors=True)