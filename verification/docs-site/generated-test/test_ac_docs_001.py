# hotdocs-criterion: sha256:43d9d76c9617323449a50dd47c586a554ecbc792abbb0238bc6b29ebaf5965dc
"""AC-DOCS-001: generate builds graph.json and index.html for a three-entity manifest."""

import importlib.util
import json
import os
import sys
from html.parser import HTMLParser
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
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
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


def _node(name, columns, pk_cols, fks):
    return {
        "unique_id": "entity.shop." + name,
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
        "primary_key": {"name": "pk_" + name, "columns": pk_cols, "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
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


def _manifest():
    mt = _load_manifest_types()
    customer = _node(
        "customer",
        [_column("id", "bigint", False), _column("email", "string", True)],
        ["id"],
        [],
    )
    orders = _node(
        "orders",
        [_column("id", "bigint", False), _column("customer_id", "bigint", False)],
        ["id"],
        [_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
    )
    order_items = _node(
        "order_items",
        [_column("id", "bigint", False), _column("order_id", "bigint", False)],
        ["id"],
        [_fk("fk_order_items_orders", ["order_id"], "entity.shop.orders", ["id"])],
    )
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.order_items": order_items,
        },
    }
    return mt.manifest_from_dict(d)


class _IdCollector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == "id" and v is not None:
                self.ids.append(v)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)


def test_ac_docs_001_generate_writes_graph_and_page(tmp_path):
    manifest = _manifest()
    out_dir = str(tmp_path / "docs")

    result = docs_site.generate(manifest, out_dir)

    expected = [
        os.path.normpath(os.path.join(out_dir, "graph.json")),
        os.path.normpath(os.path.join(out_dir, "index.html")),
    ]
    assert [os.path.normpath(os.fspath(p)) for p in result] == expected

    data = json.loads((tmp_path / "docs" / "graph.json").read_text(encoding="utf-8"))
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

    page = (tmp_path / "docs" / "index.html").read_text(encoding="utf-8")
    assert "<title>shop data model</title>" in page

    collector = _IdCollector()
    collector.feed(page)
    ids = set(collector.ids)
    assert "dmt-erd" in ids
    assert "dmt-search" in ids
    assert "tab-dictionary" in ids
    assert "tab-changes" not in ids
    assert 'data-tab="tab-changes"' not in page