# hotdocs-criterion: sha256:8b8e3444e0a70808875d27759ac43e3a5d586261fa9001398230d440a32807f0
"""AC-DOCS-008: the generated index.html works as one page from disk; the
diagram is drawn into #dmt-erd at its host's size, and every node and the
minimap lie inside #dmt-erd at the initial fit and after a resize."""

import importlib.util
import os
import sys
from pathlib import Path

import docs_site


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True):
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


def _pk(name, columns):
    return {"name": name, "columns": columns, "enforcement": "auto"}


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


def _node(name, schema, columns, *, subject_area=None, tags=None, primary_key=None, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": subject_area,
        "tags": list(tags or []),
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": list(foreign_keys or []),
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _manifest_types()
    nodes = {}
    for n in [
        _node(
            "customer",
            "core",
            [_column("id", "bigint", False), _column("email", "string", False), _column("name", "string")],
            subject_area="sales",
            tags=["pii"],
            primary_key=_pk("pk_customer", ["id"]),
        ),
        _node(
            "orders",
            "core",
            [
                _column("id", "bigint", False),
                _column("customer_id", "bigint", False),
                _column("amount", "decimal(12,2)"),
            ],
            subject_area="sales",
            primary_key=_pk("pk_orders", ["id"]),
            foreign_keys=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
        ),
        _node(
            "payment",
            "sales",
            [_column("id", "bigint", False), _column("order_id", "bigint", False)],
            primary_key=_pk("pk_payment", ["id"]),
            foreign_keys=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
        ),
        _node(
            "country",
            "ref",
            [_column("code", "string(2)", False), _column("label", "string")],
            primary_key=_pk("pk_country", ["code"]),
        ),
    ]:
        nodes[n["unique_id"]] = n
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def _assert_inside(box, host, what):
    assert box["x"] >= host["x"] - 1, (what, box, host)
    assert box["y"] >= host["y"] - 1, (what, box, host)
    assert box["x"] + box["width"] <= host["x"] + host["width"] + 1, (what, box, host)
    assert box["y"] + box["height"] <= host["y"] + host["height"] + 1, (what, box, host)


def _assert_all_inside(page):
    host = page.find(css="#dmt-erd").box()
    nodes = page.find(css="#dmt-erd .dmt-node")
    assert nodes.count() == 4
    for i in range(4):
        _assert_inside(nodes.nth(i).box(), host, "node " + str(i))
    _assert_inside(page.find(css=".dmt-minimap").box(), host, "minimap")


def test_ac_docs_008_page_draws_inside_host_and_survives_resize(browser, tmp_path):
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir))

    page = browser.open(out_dir / "index.html", width=1280, height=800)

    assert page.console_errors() == []
    assert page.blocked_requests() == []

    assert page.find(css=".dmt-counts").text() == "4 entities, 0 sources, 2 relationships"

    host = page.find(css="#dmt-erd").box()
    assert host["width"] >= 400
    assert host["height"] >= 300

    assert page.find(css="#dmt-erd .dmt-node").count() == 4
    assert page.find(css="#dmt-erd .dmt-edge").count() == 2
    assert page.find(css=".dmt-minimap rect").count() == 5

    _assert_all_inside(page)

    page.set_size(1000, 700)
    _assert_all_inside(page)

    assert page.find(css='.dmt-node[data-id="entity.shop.customer"] .dmt-col').count() == 1