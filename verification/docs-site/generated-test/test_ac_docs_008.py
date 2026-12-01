# hotdocs-criterion: sha256:861670a85d2ad168bb081b2f0f80ba7d69dceb14b25e6e6eac7565ec941df8d2
import importlib.util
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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _col(name, type_, nullable=True):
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


def _node(name, schema, columns, pk_cols, subject_area=None, tags=None, fks=None):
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
        "primary_key": {"name": "pk_" + name, "columns": pk_cols, "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": list(fks or []),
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
            "customer",
            "core",
            [
                _col("id", "bigint", False),
                _col("email", "string", False),
                _col("name", "string"),
            ],
            ["id"],
            subject_area="sales",
            tags=["pii"],
        ),
        "entity.shop.orders": _node(
            "orders",
            "core",
            [
                _col("id", "bigint", False),
                _col("customer_id", "bigint", False),
                _col("amount", "decimal(12,2)"),
            ],
            ["id"],
            subject_area="sales",
            fks=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
        ),
        "entity.shop.payment": _node(
            "payment",
            "sales",
            [
                _col("id", "bigint", False),
                _col("order_id", "bigint", False),
            ],
            ["id"],
            fks=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
        ),
        "entity.shop.country": _node(
            "country",
            "ref",
            [
                _col("code", "string(2)", False),
                _col("label", "string"),
            ],
            ["code"],
        ),
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def _inside(inner, host):
    return (
        inner["x"] >= host["x"] - 1
        and inner["y"] >= host["y"] - 1
        and inner["x"] + inner["width"] <= host["x"] + host["width"] + 1
        and inner["y"] + inner["height"] <= host["y"] + host["height"] + 1
    )


def _assert_boxes_inside(page):
    host = page.find(css="#dmt-erd").box()
    nodes = page.find(css="#dmt-erd .dmt-node")
    for i in range(4):
        box = nodes.nth(i).box()
        assert _inside(box, host), ("node", i, box, host)
    mini = page.find(css=".dmt-minimap").box()
    assert _inside(mini, host), ("minimap", mini, host)


def test_ac_docs_008(browser, tmp_path):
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

    _assert_boxes_inside(page)

    page.set_size(1000, 700)
    assert page.find(css="#dmt-erd .dmt-node").count() == 4
    _assert_boxes_inside(page)

    assert page.find(css='.dmt-node[data-id="entity.shop.customer"] .dmt-col').count() == 1