# hotdocs-criterion: sha256:234ce46d047d416b3ad63e6ea4341b38ba573e7ee0907b4daedaa4f623ea36de
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import erd_exporters


NODE_ID = "entity.shop.orders"

GRAPH = {
    "nodes": [
        {
            "id": NODE_ID,
            "name": "orders",
            "schema": "core",
            "database": None,
            "package": "shop",
            "resource_type": "entity",
            "relation_key": "core.orders",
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
                }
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

LAYOUT = {
    "direction": "LR",
    "column_mode": "keys",
    "positions": {NODE_ID: {"x": 0, "y": 0, "w": 240, "h": 54, "layer": 0}},
    "routes": {},
    "width": 240,
    "height": 54,
}


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def write_fake_layout(repo, calls_path):
    target = repo / "gen" / "erd-layout"
    target.mkdir(parents=True)
    source = (
        "def layout(graph, *, direction=\"LR\", column_mode=\"keys\"):\n"
        "    with open(" + repr(str(calls_path)) + ", \"a\") as f:\n"
        "        f.write(column_mode + \"\\n\")\n"
        "    return " + repr(LAYOUT) + "\n"
        "\n"
        "\n"
        "def node_size(node, column_mode):\n"
        "    return (240, 36)\n"
    )
    (target / "erd_layout.py").write_text(source)


def read_calls(calls_path):
    if not calls_path.exists():
        return []
    return [line for line in calls_path.read_text().splitlines() if line != ""]


def svg_width(svg):
    first = svg.split("\n", 1)[0]
    m = re.search(r'\bwidth="([^"]*)"', first)
    assert m is not None, first
    return m.group(1)


def test_ac_erdx_005(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()
    calls_path = repo / "calls.txt"
    write_fake_layout(repo, calls_path)

    # Scenario 1: svg without layout loads erd-layout from repo_root
    svg = erd_exporters.export(GRAPH, "svg", column_mode="keys", repo_root=str(repo))
    assert isinstance(svg, str)
    assert read_calls(calls_path) == ["keys"]
    assert svg_width(svg) == "280"

    # Scenario 2: given layout, or non-svg format, never loads erd-layout
    before = calls_path.read_text()
    out_svg = erd_exporters.export(GRAPH, "svg", layout=LAYOUT, repo_root=str(repo))
    out_mermaid = erd_exporters.export(GRAPH, "mermaid", repo_root=str(empty))
    assert calls_path.read_text() == before
    assert isinstance(out_svg, str)
    assert isinstance(out_mermaid, str)

    # Scenario 3: isolated copy with no gen ancestor raises ImportError
    isolated = Path(tempfile.mkdtemp()).resolve()
    try:
        assert all(p.name != "gen" for p in [isolated] + list(isolated.parents))
        copy_path = isolated / "erd_exporters.py"
        shutil.copyfile(erd_exporters.__file__, copy_path)

        saved = sys.modules.get("erd_exporters")
        try:
            isolated_mod = load_module(str(copy_path), "erd_exporters")
        finally:
            if saved is not None:
                sys.modules["erd_exporters"] = saved
            else:
                sys.modules.pop("erd_exporters", None)

        result = {}

        def run():
            try:
                isolated_mod.export(GRAPH, "svg", repo_root=str(empty))
                result["value"] = "returned"
            except BaseException as exc:  # noqa: BLE001
                result["exc"] = exc

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout=10)
        assert not thread.is_alive(), "export did not finish within 10 seconds"
        assert "exc" in result, "export returned instead of raising ImportError"
        exc = result["exc"]
        assert isinstance(exc, ImportError), repr(exc)
        assert "erd-layout" in str(exc)
    finally:
        shutil.rmtree(isolated, ignore_errors=True)