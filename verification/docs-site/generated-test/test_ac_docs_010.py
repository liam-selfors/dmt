# hotdocs-criterion: sha256:f2970134dc4563eca86fd35dbdad26038e8fb4efa631465e1521b26f3cb7f5c6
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
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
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


def _node(name, schema, subject_area, tags, columns, pk, fks):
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
        "tags": tags,
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": pk,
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
    mt = _manifest_types()
    nodes = {
        "entity.shop.customer": _node(
            "customer", "core", "sales", ["pii"],
            [
                _column("id", "bigint", False),
                _column("email", "string", False),
                _column("name", "string", True),
            ],
            _pk("pk_customer", ["id"]),
            [],
        ),
        "entity.shop.orders": _node(
            "orders", "core", "sales", [],
            [
                _column("id", "bigint", False),
                _column("customer_id", "bigint", False),
                _column("amount", "decimal(12,2)", True),
            ],
            _pk("pk_orders", ["id"]),
            [_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
        ),
        "entity.shop.payment": _node(
            "payment", "sales", None, [],
            [
                _column("id", "bigint", False),
                _column("order_id", "bigint", False),
            ],
            _pk("pk_payment", ["id"]),
            [_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
        ),
        "entity.shop.country": _node(
            "country", "ref", None, [],
            [
                _column("code", "string(2)", False),
                _column("label", "string", True),
            ],
            _pk("pk_country", ["code"]),
            [],
        ),
    }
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


def _node_css(uid):
    return '.dmt-node[data-id="' + uid + '"]'


def test_ac_docs_010_detail_panel_and_shift_click_path(browser, tmp_path):
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir))
    page = browser.open(out_dir / "index.html", width=1280, height=800)

    page.find(css=_node_css("entity.shop.customer")).click()

    assert page.find(css="#dmt-detail h2").text() == "customer"
    detail = page.find(css="#dmt-detail")
    assert "fk_orders_customer ← orders (-)" in detail.text()
    detail_box = detail.box()
    assert detail_box["width"] == 360
    table_box = page.find(css="#dmt-detail table.dmt-cols").box()
    assert table_box["x"] + table_box["width"] <= detail_box["x"] + detail_box["width"]

    th = page.find(css="#dmt-detail table.dmt-cols th")
    assert th.count() == 5
    assert th.texts() == ["column", "type", "nullable", "keys", "classification"]
    for i in range(5):
        assert th.nth(i).style("white-space") == "nowrap"

    td0 = page.find(css="#dmt-detail table.dmt-cols td").nth(0)
    assert td0.style("overflow-wrap") == "anywhere"
    assert td0.style("font-size") == "12px"

    page.find(css=_node_css("entity.shop.payment")).click(modifiers=("Shift",))

    highlighted = page.find(css=".dmt-node.dmt-highlight")
    n = highlighted.count()
    ids = [highlighted.nth(i).attribute("data-id") for i in range(n)]
    assert ids == ["entity.shop.customer", "entity.shop.orders", "entity.shop.payment"]
    assert page.url().endswith(
        "#path=entity.shop.customer,entity.shop.orders,entity.shop.payment"
    )

    assert page.console_errors() == []