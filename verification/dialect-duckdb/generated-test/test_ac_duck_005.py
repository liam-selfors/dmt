# hotdocs-criterion: sha256:b89a404a980e7ffa267790a66c093f9dde276317e04ac8ea7c37291337ccd764
"""AC-DUCK-005: DuckDB round trip of create_table/create_index through
introspection_queries and build_catalog (R-DUCK-009)."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_duckdb

duckdb = pytest.importorskip("duckdb")


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, *, nullable=True, default=None, description="",
            accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": default,
        "identity": False, "description": description, "classification": None,
        "tags": [], "accepted_values": accepted_values, "meta": {},
        "renamed_from": None,
    }


def _node(name, *, description="", columns, primary_key=None, unique_keys=None,
          foreign_keys=None, checks=None, indexes=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "s",
        "source_name": None, "description": description, "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [], "checks": checks or [],
        "indexes": indexes or [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict(metadata):
    customer = _node(
        "customer",
        description="Customers",
        columns=[
            _column("id", "bigint", nullable=False),
            _column("email", "string(320)", nullable=False),
            _column("status", "string(10)", default="'new'",
                    accepted_values=["new", "vip"]),
            _column("created_at", "timestamp_tz", default="current_timestamp"),
        ],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_customer_email", "columns": ["email"],
                      "enforcement": "auto"}],
    )
    orders = _node(
        "orders",
        columns=[
            _column("id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("amount", "decimal(10,2)"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_amount", "expression": "amount >= 0",
                 "enforcement": "auto"}],
        indexes=[{"name": "ix_orders_customer_id", "columns": ["customer_id"],
                  "unique": False}],
    )
    return {
        "metadata": metadata,
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


def _rows(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _find(catalog, name):
    nodes = field(catalog, "nodes")
    matches = [
        n for n in nodes.values()
        if str(field(n, "name")).lower() == name
        and str(field(n, "schema")).lower() == "s"
    ]
    assert len(matches) == 1, "expected one catalog node for s." + name
    return matches[0]


def test_ac_duck_005_catalog_round_trip():
    d = dialect_duckdb.dialect()

    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(
        _manifest_dict(manifest_types.new_metadata())
    )
    d.bind(manifest)
    nodes = field(manifest, "nodes")
    customer = nodes["entity.shop.customer"]
    orders = nodes["entity.shop.orders"]

    statements = list(d.create_schema("s"))
    for node in (customer, orders):
        resolved = dialect_core.resolve_enforcement(node, d.capabilities)
        statements.extend(d.create_table(node, field(resolved, "modes")))

    con = duckdb.connect(":memory:")
    try:
        for sql in statements:
            con.execute(sql)
        queries = d.introspection_queries(["s"])
        rows = {name: _rows(con, sql) for name, sql in queries.items()}
    finally:
        con.close()

    catalog = d.build_catalog(rows)

    cat_customer = _find(catalog, "customer")
    cat_orders = _find(catalog, "orders")

    # orders has no foreign key (mode test)
    assert list(field(cat_orders, "foreign_keys")) == []

    # check expressions
    order_checks = [field(c, "expression") for c in field(cat_orders, "checks")]
    assert "amount >= 0" in order_checks, order_checks
    customer_checks = [field(c, "expression") for c in field(cat_customer, "checks")]
    assert "status IN ('new', 'vip')" in customer_checks, customer_checks

    # index name
    index_names = [str(field(i, "name")).lower() for i in field(cat_orders, "indexes")]
    assert "ix_orders_customer_id" in index_names, index_names

    # customer description
    assert field(cat_customer, "description") == "Customers"

    # email in a unique key
    unique_columns = [
        [str(c).lower() for c in field(k, "columns")]
        for k in field(cat_customer, "unique_keys")
    ]
    assert any("email" in cols for cols in unique_columns), unique_columns