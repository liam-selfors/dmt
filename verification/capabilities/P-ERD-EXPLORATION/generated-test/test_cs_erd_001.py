# hotdocs-criterion: sha256:edc62caeacd1dfa232a24b0395afdde176307e2c685d4e9ededfa82f1dc7fa72
"""CS-ERD-001: "dmt docs generate" writes target/docs/index.html whose
embedded graph data has 3 nodes, 2 edges and a position for every node."""

import html
import importlib.util
import json
import re
import sys
from pathlib import Path

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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
        "      path: " + repr(db_path) + "\n"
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
        "  - name: product\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: title\n"
        "        type: string\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customer')\"\n"
        "      - name: product_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('product')\"\n",
        encoding="utf-8",
    )


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _compile(project):
    """Compile the project with compile-task's main, when it can be found."""
    gen = next(
        (p for p in Path(docs_task.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is None:
        return
    base = gen / "compile-task"
    flat = base / "compile_task.py"
    pkg = base / "compile_task" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return
    if "compile_task" in sys.modules and getattr(
        sys.modules["compile_task"], "__file__", None
    ) and Path(sys.modules["compile_task"].__file__).resolve() == path.resolve():
        compile_task = sys.modules["compile_task"]
    else:
        compile_task = load_module(str(path), "compile_task")
    code = compile_task.main(["compile"] + _common(project))
    assert code == 0, "compile failed with exit code " + repr(code)


def _embedded_data(index_text):
    match = re.search(
        r"<script[^>]*\bid=\"dmt-data\"[^>]*>(.*?)</script>",
        index_text,
        re.DOTALL,
    )
    assert match is not None, "index.html has no #dmt-data script"
    raw = match.group(1).strip()
    try:
        return json.loads(raw)
    except ValueError:
        return json.loads(html.unescape(raw))


def test_docs_generate_embeds_graph_with_nodes_edges_and_positions(tmp_path, capsys):
    project = tmp_path / "shop"
    _write_project(project)
    _compile(project)

    code = docs_task.main(["docs", "generate"] + _common(project))
    out = capsys.readouterr()
    assert code == 0, "docs generate exit " + repr(code) + ": " + out.out + out.err

    index = project / "target" / "docs" / "index.html"
    assert index.is_file()

    data = _embedded_data(index.read_text(encoding="utf-8"))
    graph = data["graph"]
    nodes = graph["nodes"]
    edges = graph["edges"]
    assert len(nodes) == 3
    assert len(edges) == 2

    node_ids = {n["id"] for n in nodes}
    assert len(node_ids) == 3
    names = sorted(n["name"] for n in nodes)
    assert names == ["customer", "orders", "product"]

    layouts = data["layouts"]
    for mode in ("keys", "all", "none"):
        assert mode in layouts, "missing layout " + mode
        positions = layouts[mode]["positions"]
        for node_id in node_ids:
            assert node_id in positions, mode + " layout has no position for " + node_id
            pos = positions[node_id]
            for key in ("x", "y", "w", "h"):
                assert isinstance(pos[key], (int, float)), (
                    mode + " position of " + node_id + " lacks " + key
                )