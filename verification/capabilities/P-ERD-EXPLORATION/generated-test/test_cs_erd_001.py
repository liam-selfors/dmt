# hotdocs-criterion: sha256:6b5e2af78366b563baa7091f9b0a916b812fd8561fb55ea19ef71ab06da1045d
import importlib.util
import json
import os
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


def _compile_task_module():
    gen = next(
        (p for p in Path(docs_task.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is None:
        return None
    base = gen / "compile-task"
    if (base / "compile_task.py").is_file():
        path = base / "compile_task.py"
    elif (base / "compile_task" / "__init__.py").is_file():
        path = base / "compile_task" / "__init__.py"
    else:
        return None
    existing = sys.modules.get("compile_task")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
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


def _extract_data(html):
    m = re.search(
        r'<script[^>]*id="dmt-data"[^>]*>(.*?)</script>', html, re.DOTALL
    )
    assert m is not None, "index.html embeds no #dmt-data script"
    return json.loads(m.group(1))


def test_cs_erd_001_docs_generate_embeds_graph_with_positions(tmp_path):
    project = tmp_path / "project"
    _write_project(project)
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    compile_task = _compile_task_module()
    if compile_task is not None:
        rc = compile_task.main(["compile"] + common)
        assert rc == 0, "dmt compile failed with exit code " + repr(rc)

    rc = docs_task.main(["docs", "generate"] + common)
    assert rc == 0, "dmt docs generate failed with exit code " + repr(rc)

    index = project / "target" / "docs" / "index.html"
    assert index.is_file()

    data = _extract_data(index.read_text(encoding="utf-8"))
    graph = field(data, "graph")
    nodes = field(graph, "nodes")
    edges = field(graph, "edges")
    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = [field(n, "id") for n in nodes]
    layouts = field(data, "layouts")
    for mode in ("keys", "all", "none"):
        layout = field(layouts, mode)
        positions = field(layout, "positions")
        for nid in node_ids:
            assert nid in positions, (
                "layout " + repr(mode) + " has no position for " + repr(nid)
            )
            pos = positions[nid]
            assert isinstance(field(pos, "x"), (int, float))
            assert isinstance(field(pos, "y"), (int, float))