# hotdocs-criterion: sha256:3748d8805fe298c463a7ba4d9dd7a4bec3a9d1ebe3e719345174e5ab21f36918
import importlib.util
import json
import re
import sys
from pathlib import Path

import dbt_importer
import docs_server
import docs_site
import docs_task
import erd_exporters
import erd_graph
import erd_layout
import erd_viewer_interact
import erd_viewer_render


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(docs_task.__file__).resolve().parents if p.name == "gen"
    )


def _load_compile_task():
    if "compile_task" in sys.modules and getattr(
        sys.modules["compile_task"], "main", None
    ):
        return sys.modules["compile_task"]
    base = _gen_dir() / "compile-task"
    path = base / "compile_task.py"
    if not path.is_file():
        path = base / "compile_task" / "__init__.py"
    return load_module(str(path), "compile_task")


def _write_project(project):
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customer')\"\n"
        "  - name: order_item\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('orders')\"\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
        encoding="utf-8",
    )


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _embedded_data(html):
    m = re.search(
        r'<script[^>]*id="dmt-data"[^>]*>(.*?)</script>', html, re.DOTALL
    )
    assert m is not None, "index.html has no #dmt-data script"
    return json.loads(m.group(1))


def test_cs_erd_001_docs_generate_embeds_graph_with_positions(tmp_path):
    project = tmp_path / "project"
    _write_project(project)

    compile_task = _load_compile_task()
    rc = compile_task.main(["compile"] + _common(project))
    assert rc == 0, "dmt compile failed"

    rc = docs_task.main(["docs", "generate"] + _common(project))
    assert rc == 0

    index = project / "target" / "docs" / "index.html"
    assert index.is_file()

    data = _embedded_data(index.read_text(encoding="utf-8"))
    graph = field(data, "graph")
    nodes = field(graph, "nodes")
    edges = field(graph, "edges")
    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = {field(n, "id") for n in nodes}
    assert len(node_ids) == 3

    layouts = field(data, "layouts")
    assert layouts, "no layouts embedded"
    for mode in ("keys", "all", "none"):
        layout = field(layouts, mode)
        positions = field(layout, "positions")
        for nid in node_ids:
            assert nid in positions, "no position for " + nid + " in " + mode
            pos = positions[nid]
            for key in ("x", "y", "w", "h"):
                assert isinstance(field(pos, key), int)