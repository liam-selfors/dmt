# hotdocs-criterion: sha256:053f58467bb2895a97877d93fd6e3ac3bc737cbb673b282c00b900b77b3cf7a1
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _make_dialect():
    dc = _dep("dialect-core")

    class FakeDuckDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def quote_identifier(self, name):
            return name

        def render_type(self, type_text):
            return type_text

        def normalize_physical(self, text):
            return text

        def logical_type(self, physical):
            return physical

        def string_literal(self, value):
            return value

        def render_default(self, text):
            return text

        def normalize_default(self, raw):
            return raw

    d = FakeDuckDialect()
    try:
        d.name = "duckdb"
        d.variant = None
    except Exception:
        pass
    return d


def _columns(mt, catalog):
    def meta(t):
        return {"physical_type": t} if catalog else {}

    return [
        mt.Column(name="customer_id", type="bigint", nullable=False, meta=meta("bigint")),
        mt.Column(name="full_name", type="string", nullable=True, meta=meta("string")),
    ]


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def test_ac_diff_001_rename_and_create():
    mt = _dep("manifest-types")

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=_columns(mt, False),
        renamed_from="client",
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )

    client = mt.Node(
        unique_id="table.core.client",
        resource_type="table",
        package=None,
        name="client",
        database=None,
        schema="core",
        columns=_columns(mt, True),
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={client.unique_id: client},
    )

    dialect = _make_dialect()
    modes = {customer.unique_id: {}, orders.unique_id: {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = sorted((field(c, "kind"), field(c, "relation_key")) for c in changes)
    assert summary == [
        ("create_table", "core.orders"),
        ("rename_table", "core.customer"),
    ], summary

    rename = next(c for c in changes if field(c, "kind") == "rename_table")
    assert field(rename, "unique_id") == "entity.shop.customer"
    assert dict(field(rename, "detail")) == {"from": "client", "to": "customer"}
    assert field(rename, "classification") == "safe"

    create = next(c for c in changes if field(c, "kind") == "create_table")
    assert field(create, "unique_id") == "entity.shop.orders"
    assert field(create, "classification") == "additive"
    assert dict(field(create, "detail")) == {}

    customer_column_changes = [
        c for c in changes
        if field(c, "unique_id") == "entity.shop.customer" and field(c, "column") is not None
    ]
    assert customer_column_changes == []