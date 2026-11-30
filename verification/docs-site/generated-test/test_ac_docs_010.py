# hotdocs-criterion: sha256:b3c617aecbf8166db466f88e465961cfc95405c53c0fce170153f92e473f5a45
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
    existing = sys.modules.get("manifest_types")
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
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
    nodes = [
        _node(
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
        ),
        _node(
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
        ),
        _node(
            "payment",
            "sales",
            [
                _column("id", "bigint", False),
                _column("order_id", "bigint", False),
            ],
            primary_key=_pk("pk_payment", ["id"]),
            foreign_keys=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
        ),
        _node(
            "country",
            "ref",
            [
                _column("code", "string(2)", False),
                _column("label", "string", True),
            ],
            primary_key=_pk("pk_country", ["code"]),
        ),
    ]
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
        "nodes": {n["unique_id"]: n for n in nodes},
    }
    return mt.manifest_from_dict(d)


def test_ac_docs_010_detail_and_shift_click_path(tmp_path, browser):
    out = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out))
    page = browser.open(out / "index.html", width=1280, height=800)

    page.find(css='.dmt-node[data-id="entity.shop.customer"]').click()

    detail = page.find(css="#dmt-detail")
    assert page.find(css="#dmt-detail h2").text() == "customer"
    assert "fk_orders_customer ← orders (-)" in detail.text()
    table_box = page.find(css="#dmt-detail table.dmt-cols").box()
    detail_box = detail.box()
    assert table_box["x"] + table_box["width"] <= detail_box["x"] + detail_box["width"]

    page.find(css='.dmt-node[data-id="entity.shop.payment"]').click(modifiers=("Shift",))

    highlighted = page.find(css=".dmt-node.dmt-highlight")
    n = highlighted.count()
    ids = [highlighted.nth(i).attribute("data-id") for i in range(n)]
    assert ids == [
        "entity.shop.customer",
        "entity.shop.orders",
        "entity.shop.payment",
    ]
    assert page.url().endswith(
        "#path=entity.shop.customer,entity.shop.orders,entity.shop.payment"
    )
    assert page.console_errors() == []