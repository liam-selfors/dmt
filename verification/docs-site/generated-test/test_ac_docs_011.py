# hotdocs-criterion: sha256:c199460cc5a7ed87f1ada5ee0759acac554c2f7b5ecde7f4b079be3fa26a0bd7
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


def _node(name, schema, columns, *, subject_area=None, tags=None, pk=None, fks=None):
    uid = "entity.shop." + name
    return uid, {
        "unique_id": uid,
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
    nodes = dict(
        [
            _node(
                "customer",
                "core",
                [
                    _column("id", "bigint", False),
                    _column("email", "string", False),
                    _column("name", "string"),
                ],
                subject_area="sales",
                tags=["pii"],
                pk=_pk("pk_customer", ["id"]),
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
                pk=_pk("pk_orders", ["id"]),
                fks=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"])],
            ),
            _node(
                "payment",
                "sales",
                [
                    _column("id", "bigint", False),
                    _column("order_id", "bigint", False),
                ],
                pk=_pk("pk_payment", ["id"]),
                fks=[_fk("fk_payment_orders", ["order_id"], "entity.shop.orders", ["id"])],
            ),
            _node(
                "country",
                "ref",
                [
                    _column("code", "string(2)", False),
                    _column("label", "string"),
                ],
                pk=_pk("pk_country", ["code"]),
            ),
        ]
    )
    data = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(data)


def test_ac_docs_011_schema_filter_and_column_mode(tmp_path, browser):
    out_dir = tmp_path / "docs"
    docs_site.generate(_manifest(), str(out_dir))

    page = browser.open(out_dir / "index.html", width=1280, height=800)

    box = page.find(css='#dmt-filters input[data-filter="schemas"][value="sales"]')
    box.check()

    nodes = page.find(css="#dmt-erd .dmt-node")
    edges = page.find(css="#dmt-erd .dmt-edge")
    assert nodes.count() == 1
    assert nodes.attribute("data-id") == "entity.shop.payment"
    assert edges.count() == 0

    box.uncheck()
    assert page.find(css="#dmt-erd .dmt-node").count() == 4
    assert page.find(css="#dmt-erd .dmt-edge").count() == 2

    mode = page.find(css="#dmt-column-mode")
    mode.select("all")
    assert page.find(css="#dmt-erd .dmt-col").count() == 10

    mode.select("none")
    assert page.find(css="#dmt-erd .dmt-col").count() == 0

    assert page.console_errors() == []