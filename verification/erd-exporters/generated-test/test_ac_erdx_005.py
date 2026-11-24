# hotdocs-criterion: sha256:5280dd9c828f1acf38fb0d791ff41c1250cd9845ae83daad28f370b750eb23f4
import importlib.util
import shutil
import sys
import threading
from pathlib import Path

import pytest

import erd_exporters


NODE_ID = "entity.shop.orders"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def make_graph():
    return {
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


def make_layout():
    return {
        "direction": "LR",
        "column_mode": "keys",
        "positions": {NODE_ID: {"x": 0, "y": 0, "w": 240, "h": 54, "layer": 0}},
        "routes": {},
        "width": 240,
        "height": 54,
    }


@pytest.fixture
def saved_modules():
    names = ["erd_layout", "erd_exporters_isolated"]
    saved = {n: sys.modules.get(n) for n in names}
    yield
    for n, m in saved.items():
        if m is None:
            sys.modules.pop(n, None)
        else:
            sys.modules[n] = m


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    dep = root / "gen" / "erd-layout"
    dep.mkdir(parents=True)
    log = root / "calls.txt"
    src = (
        "LAYOUT = " + repr(make_layout()) + "\n"
        "LOG = " + repr(str(log)) + "\n"
        "import copy\n"
        "\n"
        "def layout(graph, *, column_mode='keys', direction='LR'):\n"
        "    with open(LOG, 'a') as fh:\n"
        "        fh.write(column_mode + '\\n')\n"
        "    return copy.deepcopy(LAYOUT)\n"
        "\n"
        "def node_size(node, column_mode):\n"
        "    return (240, 54)\n"
    )
    (dep / "erd_layout.py").write_text(src)
    return root


@pytest.fixture
def empty(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    return d


def read_calls(repo):
    p = repo / "calls.txt"
    return p.read_text() if p.exists() else ""


def test_ac_erdx_005(repo, empty, tmp_path, saved_modules):
    graph = make_graph()

    # Part 1: svg without a layout loads the fake erd-layout once with column_mode.
    out = erd_exporters.export(graph, "svg", column_mode="keys", repo_root=str(repo))
    assert isinstance(out, str)
    calls = read_calls(repo)
    assert [line for line in calls.splitlines() if line != ""] == ["keys"]
    first_line = out.split("\n")[0]
    assert 'width="280"' in first_line

    # Part 2: a given layout, and a non-svg format, never load erd-layout.
    before = read_calls(repo)
    out_svg = erd_exporters.export(graph, "svg", layout=make_layout(), repo_root=str(repo))
    out_mmd = erd_exporters.export(graph, "mermaid", repo_root=str(empty))
    assert read_calls(repo) == before
    assert isinstance(out_svg, str)
    assert isinstance(out_mmd, str)

    # Part 3: an isolated copy with no gen ancestor raises ImportError naming erd-layout.
    iso = tmp_path / "isolated"
    iso.mkdir()
    if any(p.name == "gen" for p in iso.resolve().parents):
        pytest.skip("temporary directory has a 'gen' ancestor")
    src_file = Path(erd_exporters.__file__).resolve()
    if src_file.name == "__init__.py":
        dest_dir = iso / "erd_exporters"
        shutil.copytree(src_file.parent, dest_dir)
        dest = dest_dir / "__init__.py"
    else:
        dest = iso / "erd_exporters.py"
        shutil.copyfile(src_file, dest)
    isolated = load_module(str(dest), "erd_exporters_isolated")

    result = {}

    def run():
        try:
            isolated.export(make_graph(), "svg", repo_root=str(empty))
            result["outcome"] = "returned"
        except BaseException as exc:  # noqa: BLE001
            result["outcome"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(10)
    assert not t.is_alive(), "export did not finish within 10 seconds"
    exc = result.get("outcome")
    assert isinstance(exc, ImportError), "expected ImportError, got " + repr(exc)
    assert "erd-layout" in str(exc)