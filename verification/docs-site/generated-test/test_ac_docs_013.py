# hotdocs-criterion: sha256:540ffaed06590777d1edc734635b5a937b498bb7cbbe1bd83cc23cb86865cb55
"""AC-DOCS-013 (covers R-DOCS-006): with a plan, the Changes tab lists the
plan step, the "changed only" filter keeps only the changed node with its
change class, and clicking a referenced node shows the enforcement mode of
the referencing foreign key in the detail panel, with no console error."""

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


def _node(name, schema, columns, *, subject_area=None, tags=None,
          primary_key=None, foreign_keys=None):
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
            "customer", "core",
            [
                _column("id", "bigint", False),
                _column("email", "string", False),
                _column("name", "string"),
            ],
            subject_area="sales", tags=["pii"],
            primary_key=_pk("pk_customer", ["id"]),
        ),
        _node(
            "orders", "core",
            [
                _column("id", "bigint", False),
                _column("customer_id", "bigint", False),
                _column("amount", "decimal(12,2)"),
            ],
            subject_area="sales",
            primary_key=_pk("pk_orders", ["id"]),
            foreign_keys=[_fk("fk_orders_customer", ["customer_id"],
                              "entity.shop.customer", ["id"])],
        ),
        _node(
            "payment", "sales",
            [
                _column("id", "bigint", False),
                _column("order_id", "bigint", False),
            ],
            primary_key=_pk("pk_payment", ["id"]),
            foreign_keys=[_fk("fk_payment_orders", ["order_id"],
                              "entity.shop.orders", ["id"])],
        ),
        _node(
            "country", "ref",
            [
                _column("code", "string(2)", False),
                _column("label", "string"),
            ],
            primary_key=_pk("pk_country", ["code"]),
        ),
    ]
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
        "nodes": {n["unique_id"]: n for n in nodes},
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


def test_ac_docs_013_changes_changed_only_and_referenced_by_mode(browser, tmp_path):
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir), plan=PLAN)

    page = browser.open(out_dir / "index.html", width=1280, height=800)

    page.find(role="button", name="Changes").click()
    rows = page.find(css="#dmt-changes-body tr")
    assert rows.count() == 1
    assert "add column core.orders.note" in rows.texts()[0]

    page.find(role="button", name="Diagram").click()
    changed_only = page.find(css='#dmt-filters input[data-filter="changedOnly"]')
    changed_only.check()

    nodes = page.find(css="#dmt-erd .dmt-node")
    assert nodes.count() == 1
    assert nodes.attribute("data-id") == "entity.shop.orders"
    assert "chg-changed" in (nodes.attribute("class") or "")

    changed_only.uncheck()
    page.find(css='.dmt-node[data-id="entity.shop.customer"]').click()

    detail_text = page.find(css="#dmt-detail").text()
    assert "fk_orders_customer ← orders (test)" in detail_text

    assert page.console_errors() == []