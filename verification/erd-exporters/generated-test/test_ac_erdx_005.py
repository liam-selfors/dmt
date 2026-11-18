# hotdocs-criterion: sha256:c7ed08e06c3e50ad41dffb83ddd7c3cda84d937e5fde8e3cae4a18ef9aa36e3c
import importlib.util
import re
import shutil
import sys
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


GRAPH = {
    "nodes": [
        {
            "id": "entity.shop.orders",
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
    "positions": {
        "entity.shop.orders": {"x": 0, "y": 0, "w": 240, "h": 54, "layer": 0}
    },
    "routes": {},
    "width": 240,
    "height": 54,
}


def _svg_width(svg):
    m = re.search(r"<svg\b[^>]*?\swidth=\"([^\"]*)\"", svg)
    assert m is not None, svg
    return m.group(1)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    pkg = root / "gen" / "erd-layout"
    pkg.mkdir(parents=True)
    calls = root / "calls.txt"
    src = (
        "def layout(graph, *, column_mode=\"keys\", direction=\"LR\"):\n"
        "    with open(" + repr(str(calls)) + ", \"a\") as f:\n"
        "        f.write(column_mode + \"\\n\")\n"
        "    return " + repr(LAYOUT) + "\n"
        "\n"
        "\n"
        "def node_size(node, column_mode):\n"
        "    return (240, 54)\n"
    )
    (pkg / "erd_layout.py").write_text(src)
    return root


@pytest.fixture
def empty(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    return d


def _read_calls(repo):
    p = repo / "calls.txt"
    return p.read_text() if p.exists() else ""


def test_ac_erdx_005_uses_fake_layout_for_svg(repo):
    out = erd_exporters.export(GRAPH, "svg", column_mode="keys", repo_root=str(repo))
    assert isinstance(out, str)
    assert _read_calls(repo).splitlines() == ["keys"]
    assert _svg_width(out) == "280"


def test_ac_erdx_005_given_layout_and_non_svg_do_not_load(repo, empty):
    erd_exporters.export(GRAPH, "svg", column_mode="keys", repo_root=str(repo))
    before = _read_calls(repo)

    svg = erd_exporters.export(GRAPH, "svg", layout=LAYOUT, repo_root=str(repo))
    mermaid = erd_exporters.export(GRAPH, "mermaid", repo_root=str(empty))

    assert _read_calls(repo) == before
    assert isinstance(svg, str)
    assert isinstance(mermaid, str)


def test_ac_erdx_005_missing_erd_layout_raises_import_error(tmp_path_factory, empty):
    src_file = Path(erd_exporters.__file__).resolve()
    isolated_dir = tmp_path_factory.mktemp("isolated_exporters")
    assert not any(p.name == "gen" for p in isolated_dir.resolve().parents)
    assert not any(p.name == "gen" for p in empty.resolve().parents)
    copied = isolated_dir / "erd_exporters.py"
    shutil.copyfile(str(src_file), str(copied))

    module_name = "erd_exporters_isolated_ac_erdx_005"
    saved = sys.modules.get(module_name)
    try:
        module = load_module(str(copied), module_name)

        result = {}

        def run():
            try:
                result["value"] = module.export(GRAPH, "svg", repo_root=str(empty))
            except BaseException as exc:  # noqa: BLE001
                result["exc"] = exc

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(10)
        assert not t.is_alive(), "export did not return within 10 seconds"
        assert "exc" in result, "expected ImportError, got " + repr(result.get("value"))
        exc = result["exc"]
        assert isinstance(exc, ImportError), repr(exc)
        assert "erd-layout" in str(exc)
    finally:
        if saved is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = saved