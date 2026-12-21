# hotdocs-criterion: sha256:8e46c198aa9a637700fced77bdc64aeec585771c86dac4581ff8173f12e7e4e8
"""AC-DOCS-008: the generated index.html works as one assembled page from disk.

Covers R-DOCS-006.
"""

import importlib.util
import sys
from pathlib import Path

import docs_site


def _load_module(path, module_name):
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == Path(path).resolve():
            return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_dependency(slug):
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return _load_module(path, module_name)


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
    return {"name": name, "columns": list(columns), "enforcement": "auto"}


def _fk(name, columns, ref_uid, ref_columns):
    return {
        "name": name,
        "columns": list(columns),
        "ref_unique_id": ref_uid,
        "referenced_columns": list(ref_columns),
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


def _build_manifest():
    mt = _load_dependency("manifest-types")
    customer = _node(
        "customer",
        "core",
        [
            _column("id", "bigint", False),
            _column("email", "string", False),
            _column("name", "string", True),
        ],
        subject_area="sales",
        tags=["pii"],
        primary_key=_pk("pk_customer", ["id"]),
    )
    orders = _node(
        "orders",
        "core",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "decimal(12,2)", True),
        ],
        subject_area="sales",
        primary_key=_pk("pk_orders", ["id"]),
        foreign_keys=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
    )
    payment = _node(
        "payment",
        "sales",
        [
            _column("id", "bigint", False),
            _column("order_id", "bigint", False),
        ],
        primary_key=_pk("pk_payment", ["id"]),
        foreign_keys=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
    )
    country = _node(
        "country",
        "ref",
        [
            _column("code", "string(2)", False),
            _column("label", "string", True),
        ],
        primary_key=_pk("pk_country", ["code"]),
    )
    data = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.country": country,
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.payment": payment,
        },
    }
    return mt.manifest_from_dict(data)


def _assert_inside(box, host, what):
    assert box["x"] >= host["x"] - 1, (what, box, host)
    assert box["y"] >= host["y"] - 1, (what, box, host)
    assert box["x"] + box["width"] <= host["x"] + host["width"] + 1, (what, box, host)
    assert box["y"] + box["height"] <= host["y"] + host["height"] + 1, (what, box, host)


def _assert_five_boxes_inside(page):
    host = page.find(css="#dmt-erd").box()
    nodes = page.find(css="#dmt-erd .dmt-node")
    for i in range(4):
        _assert_inside(nodes.nth(i).box(), host, "node " + str(i))
    _assert_inside(page.find(css=".dmt-minimap").box(), host, "minimap")


def test_ac_docs_008_assembled_page_draws_inside_host(browser, tmp_path):
    manifest = _build_manifest()
    out_dir = tmp_path / "docs"
    docs_site.generate(manifest, str(out_dir))

    page = browser.open(out_dir / "index.html", width=1280, height=800)

    assert page.console_errors() == []
    assert page.blocked_requests() == []

    assert page.find(css=".dmt-counts").text() == "4 entities, 0 sources, 2 relationships"

    host = page.find(css="#dmt-erd").box()
    assert host["width"] >= 400, host
    assert host["height"] >= 300, host

    assert page.find(css="#dmt-erd .dmt-node").count() == 4
    assert page.find(css="#dmt-erd .dmt-edge").count() == 2
    assert page.find(css=".dmt-minimap rect").count() == 5

    _assert_five_boxes_inside(page)

    page.set_size(1000, 700)

    assert page.find(css="#dmt-erd .dmt-node").count() == 4
    _assert_five_boxes_inside(page)

    assert page.find(css='.dmt-node[data-id="entity.shop.customer"] .dmt-col').count() == 1