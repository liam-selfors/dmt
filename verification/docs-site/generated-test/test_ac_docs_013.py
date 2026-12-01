# hotdocs-criterion: sha256:60f73bda15dc8580c2a27943d194ba53f715c59e62535416f4a8be7d188be302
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
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(path, "manifest_types")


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


def _node(name, schema, columns, *, subject_area=None, tags=None, pk=None, fks=None):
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
        "primary_key": pk,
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
            subject_area="sales",
            tags=["pii"],
            pk=_pk("pk_customer", ["id"]),
        ),
        "entity.shop.orders": _node(
            "orders",
            "core",
            [
                _col("id", "bigint", False),
                _col("customer_id", "bigint", False),
                _col("amount", "decimal(12,2)"),
            ],
            subject_area="sales",
            pk=_pk("pk_orders", ["id"]),
            fks=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
        ),
        "entity.shop.payment": _node(
            "payment",
            "sales",
            [
                _col("id", "bigint", False),
                _col("order_id", "bigint", False),
            ],
            pk=_pk("pk_payment", ["id"]),
            fks=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
        ),
        "entity.shop.country": _node(
            "country",
            "ref",
            [
                _col("code", "string(2)", False),
                _col("label", "string"),
            ],
            pk=_pk("pk_country", ["code"]),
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


PLAN = {
    "steps": [
        {
            "index": 1,
            "kind": "add_column",
            "classification": "additive",
            "unique_id": "entity.shop.orders",
            "relation_key": "core.orders",
            "description": "add column core.orders.note",
            "sql": ["ALTER TABLE core.orders ADD COLUMN note VARCHAR"],
        }
    ],
    "enforcement": {"entity.shop.orders": {"fk_orders_customer": "test"}},
    "summary": {"additive": 1, "safe": 0, "destructive": 0},
    "warnings": [],
}


def test_ac_docs_013_changes_tab_changed_only_filter_and_referenced_by(browser, tmp_path):
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir), plan=PLAN)

    page = browser.open(out_dir / "index.html", width=1280, height=800)

    page.find(role="button", name="Changes").click()
    rows = page.find(css="#dmt-changes-body tr")
    assert rows.count() == 1
    assert "add column core.orders.note" in rows.text()

    page.find(role="button", name="Diagram").click()
    page.find(css='#dmt-filters input[data-filter="changedOnly"]').check()

    nodes = page.find(css="#dmt-erd .dmt-node")
    assert nodes.count() == 1
    assert nodes.attribute("data-id") == "entity.shop.orders"
    assert "chg-changed" in (nodes.attribute("class") or "")

    page.find(css='#dmt-filters input[data-filter="changedOnly"]').uncheck()
    page.find(css='.dmt-node[data-id="entity.shop.customer"]').click()

    detail = page.find(css="#dmt-detail").text()
    assert "fk_orders_customer ← orders (test)" in detail

    assert page.console_errors() == []