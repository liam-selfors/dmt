# hotdocs-criterion: sha256:c04478ddeb0a7501adfd50a1ec44c1c28bc3bf54bc4a9ccef2973386c39516d4
import importlib.util
import os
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


def _tool_dependency_path(slug):
    gen = next(p for p in Path(docs_task.__file__).resolve().parents if p.name == "gen")
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _write_project(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(root / "dev.duckdb")
    (root / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    models = root / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: email\n"
        "        type: string\n"
        "    primary_key: [customer_id]\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "    primary_key: [order_id]\n"
        "    foreign_keys:\n"
        "      - name: fk_orders_customer\n"
        "        columns: [customer_id]\n"
        "        references: " + repr("ref('customer')").replace("\\'", "''") + "\n"
    )


def _loaded_erd_exporters():
    path = _tool_dependency_path("erd-exporters").resolve()
    existing = sys.modules.get("erd_exporters")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "erd_exporters")


def _node_ids(graph):
    return [field(n, "id") for n in field(graph, "nodes")]


def _edges(graph):
    return list(field(graph, "edges"))


def test_ac_doct_009_erd_export_selection_restricts_graph(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = tmp_path / "shop"
    _write_project(project)
    d = str(project)

    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot"])
    assert rc == 0
    capsys.readouterr()

    exporters = _loaded_erd_exporters()
    recorded = []

    def fake_export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
        recorded.append(graph)
        return ""

    monkeypatch.setattr(exporters, "export", fake_export)

    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot", "-s", "orders"])
    assert rc == 0
    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot", "-s", "+orders"])
    assert rc == 0
    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "dot"])
    assert rc == 0
    capsys.readouterr()

    assert len(recorded) == 3

    first, second, third = recorded

    assert _node_ids(first) == ["entity.shop.orders"]
    assert _edges(first) == []

    for graph in (second, third):
        assert sorted(_node_ids(graph)) == ["entity.shop.customer", "entity.shop.orders"]
        edges = _edges(graph)
        assert len(edges) == 1
        edge = edges[0]
        assert field(edge, "source") == "entity.shop.orders"
        assert field(edge, "target") == "entity.shop.customer"
        assert field(edge, "name") == "fk_orders_customer"