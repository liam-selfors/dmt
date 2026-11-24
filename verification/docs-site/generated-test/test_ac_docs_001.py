# hotdocs-criterion: sha256:487c01fa8404a439a4a5117c1e57ddf12c7f5ae064fa06515d0413e806f7940f
import importlib.util
import json
import re
import sys
from pathlib import Path

import docs_site


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _fk(name, columns, ref, ref_cols):
    return {
        "name": name,
        "columns": columns,
        "ref_unique_id": ref,
        "referenced_columns": ref_cols,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, columns, pk_name, pk_cols, fks):
    uid = "entity.shop." + name
    return {
        "unique_id": uid,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": {"name": pk_name, "columns": pk_cols, "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _load_manifest_types()
    customer = _node(
        "customer",
        [_column("id", "bigint", False), _column("email", "varchar", True)],
        "pk_customer",
        ["id"],
        [],
    )
    orders = _node(
        "orders",
        [_column("id", "bigint", False), _column("customer_id", "bigint", False)],
        "pk_orders",
        ["id"],
        [_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
    )
    items = _node(
        "order_items",
        [_column("id", "bigint", False), _column("order_id", "bigint", False)],
        "pk_order_items",
        ["id"],
        [_fk("fk_order_items_orders", ["order_id"], "entity.shop.orders", ["id"])],
    )
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "inv-1",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            customer["unique_id"]: customer,
            orders["unique_id"]: orders,
            items["unique_id"]: items,
        },
    }
    return mt.manifest_from_dict(d)


def _has_id(html, ident):
    return re.search(r"id\s*=\s*[\"']" + re.escape(ident) + r"[\"']", html) is not None


def test_ac_docs_001_generate_writes_graph_and_index(tmp_path):
    manifest = _manifest()
    out_dir = tmp_path / "docs"

    result = docs_site.generate(manifest, str(out_dir))

    expected = [str(out_dir / "graph.json"), str(out_dir / "index.html")]
    assert [str(p) for p in result] == expected

    graph_path = out_dir / "graph.json"
    index_path = out_dir / "index.html"
    assert graph_path.is_file()
    assert index_path.is_file()

    data = json.loads(graph_path.read_text(encoding="utf-8"))
    graph = data["graph"]
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2

    node_ids = {n["id"] for n in graph["nodes"]}
    assert node_ids == {
        "entity.shop.customer",
        "entity.shop.orders",
        "entity.shop.order_items",
    }

    layouts = data["layouts"]
    assert set(layouts.keys()) == {"keys", "all", "none"}
    for mode in ("keys", "all", "none"):
        positions = layouts[mode]["positions"]
        for nid in node_ids:
            assert nid in positions, (mode, nid)

    assert "plan" in data
    assert data["plan"] is None

    html = index_path.read_text(encoding="utf-8")
    assert "<title>shop data model</title>" in html
    assert _has_id(html, "dmt-erd")
    assert _has_id(html, "dmt-search")
    assert _has_id(html, "tab-dictionary")
    assert not _has_id(html, "tab-changes")
    assert re.search(r"data-tab\s*=\s*[\"']tab-changes[\"']", html) is None