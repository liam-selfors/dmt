# hotdocs-criterion: sha256:79f240420adc23508f4dfe7fe3887f42d3df07a913d720f481081027728744df
import copy
import importlib.util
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
                },
                {
                    "name": "note",
                    "type": "text",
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

# Layout width 240 -> svg width 240 + 40 = 280.
LAYOUT = {
    "direction": "LR",
    "column_mode": "keys",
    "positions": {
        "entity.shop.orders": {"x": 0, "y": 0, "w": 240, "h": 54, "layer": 0},
    },
    "routes": {},
    "width": 240,
    "height": 54,
}


@pytest.fixture(autouse=True)
def restore_sys_modules():
    saved = dict(sys.modules)
    yield
    for name in list(sys.modules):
        if name not in saved:
            del sys.modules[name]
    for name, mod in saved.items():
        if sys.modules.get(name) is not mod:
            sys.modules[name] = mod


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    pkg = repo / "gen" / "erd-layout"
    pkg.mkdir(parents=True)
    log = repo / "calls.txt"
    source = (
        "import copy\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "LAYOUT = " + repr(LAYOUT) + "\n"
        + "\n"
        + "def layout(graph, *, direction='LR', column_mode='keys'):\n"
        + "    with open(LOG, 'a') as fh:\n"
        + "        fh.write(str(column_mode) + '\\n')\n"
        + "    return copy.deepcopy(LAYOUT)\n"
        + "\n"
        + "def node_size(node, column_mode):\n"
        + "    return (240, 54)\n"
    )
    (pkg / "erd_layout.py").write_text(source)
    empty = tmp_path / "empty"
    empty.mkdir()
    return repo, empty, log


def read_log(log):
    if not log.exists():
        return []
    return [line for line in log.read_text().splitlines() if line != ""]


def svg_width(svg):
    first = svg.split("\n", 1)[0]
    marker = 'width="'
    start = first.index(marker) + len(marker)
    return first[start:first.index('"', start)]


def test_svg_without_layout_loads_fake_erd_layout(tmp_path):
    repo, empty, log = make_repo(tmp_path)
    svg = erd_exporters.export(copy.deepcopy(GRAPH), "svg", column_mode="keys", repo_root=str(repo))
    assert read_log(log) == ["keys"]
    assert svg_width(svg) == "280"


def test_given_layout_and_non_svg_never_load_erd_layout(tmp_path):
    repo, empty, log = make_repo(tmp_path)
    erd_exporters.export(copy.deepcopy(GRAPH), "svg", column_mode="keys", repo_root=str(repo))
    before = log.read_text()

    svg = erd_exporters.export(
        copy.deepcopy(GRAPH), "svg", layout=copy.deepcopy(LAYOUT), repo_root=str(repo)
    )
    mermaid = erd_exporters.export(copy.deepcopy(GRAPH), "mermaid", repo_root=str(empty))

    assert log.read_text() == before
    assert isinstance(svg, str)
    assert isinstance(mermaid, str)


def test_missing_erd_layout_raises_import_error_without_looping(tmp_path):
    repo, empty, log = make_repo(tmp_path)
    isolated = tmp_path / "isolated"
    isolated.mkdir()
    resolved = isolated.resolve()
    if any(p.name == "gen" for p in [resolved] + list(resolved.parents)):
        pytest.skip("temporary directory has a 'gen' ancestor")

    src = Path(erd_exporters.__file__).resolve()
    dest = isolated / "erd_exporters.py"
    shutil.copyfile(str(src), str(dest))
    module = load_module(str(dest), "erd_exporters_isolated_copy")

    outcome = {}

    def run():
        try:
            outcome["result"] = module.export(copy.deepcopy(GRAPH), "svg", repo_root=str(empty))
        except BaseException as exc:  # noqa: BLE001
            outcome["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(10)
    assert not thread.is_alive(), "export did not finish within 10 seconds"
    assert "error" in outcome, "export returned instead of raising ImportError"
    assert isinstance(outcome["error"], ImportError)
    assert "erd-layout" in str(outcome["error"])