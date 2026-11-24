# hotdocs-criterion: sha256:b425e15393e210162c621b7903a1d511030f6ce73bfaa563fb631304df31f3c2
"""AC-ORA-008: every DDL statement the Oracle dialect renders parses with
sqlglot read="oracle" without raising (R-ORA-007)."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest
import sqlglot

import dialect_oracle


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
        p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000000",
    }


def _column(name, type_, nullable=True, default=None, identity=False, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns, **extra):
    node = {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }
    node.update(extra)
    return node


def _manifest_dict():
    customer = _node(
        "customer",
        [
            _column("customer_id", "bigint", nullable=False, description="Customer key"),
            _column("full_name", "string(200)", description="Full name"),
        ],
        description="Customers",
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )
    orders_columns = [
        _column("order_id", "bigint", nullable=False, identity=True, description="Surrogate key"),
        _column("customer_id", "bigint", description="Customer reference"),
        _column("code", "string(40)", nullable=False, description="Business code"),
        _column("notes", "string", description="Free notes"),
        _column("short_text", "string(100)", default="'n/a'", description="Short text"),
        _column("long_text", "string(5000)", description="Long text"),
        _column("flag_code", "char(3)", description="Fixed width"),
        _column("small_n", "smallint", default="0", description="Small number"),
        _column("int_n", "integer", description="Integer number"),
        _column("big_n", "bigint", description="Big number"),
        _column("amount", "decimal(12,2)", nullable=False, default="0", description="Amount"),
        _column("ratio32", "float32", description="Single precision"),
        _column("ratio64", "float64", description="Double precision"),
        _column("is_active", "boolean", nullable=False, default="true", description="Active flag"),
        _column("is_deleted", "boolean", default="false", description="Deleted flag"),
        _column("order_date", "date", default="current_date", description="Order date"),
        _column("created_at", "timestamp", default="current_timestamp", description="Created"),
        _column("updated_at", "timestamp_tz", description="Updated with zone"),
        _column("payload_bin", "binary", description="Binary payload"),
        _column("hash_bin", "binary(16)", description="Short binary"),
        _column("big_bin", "binary(3000)", description="Long binary"),
        _column("doc", "json", description="JSON document"),
        _column("ext_id", "uuid", description="External id"),
    ]
    orders = _node(
        "orders",
        orders_columns,
        description="Customer's orders",
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_orders_code", "columns": ["code"], "enforcement": "auto"}],
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["customer_id"],
                "on_delete": "cascade",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        checks=[{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "auto"}],
        indexes=[
            {"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False},
            {"name": "ux_orders_ext_id", "columns": ["ext_id"], "unique": True},
        ],
        physical={"oracle": {"tablespace": "users", "compress": True, "pctfree": 10}},
        grants=[{"privilege": "select", "to": ["analyst", "reporter"]}],
    )
    return {
        "metadata": _metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "oracle",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def _collect_statements():
    mt = _manifest_types()
    manifest = mt.manifest_from_dict(_manifest_dict())
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    customer = nodes["entity.shop.customer"]

    d = dialect_oracle.dialect()
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    modes = {
        "pk_orders": "native",
        "uq_orders_code": "native",
        "fk_orders_customer": "native",
        "ck_orders_amount": "native",
    }
    customer_modes = {"pk_customer": "native"}

    columns = list(field(orders, "columns"))
    by_name = {field(c, "name"): c for c in columns}
    pk = field(orders, "primary_key")
    uq = field(orders, "unique_keys")[0]
    fk = field(orders, "foreign_keys")[0]
    ck = field(orders, "checks")[0]
    indexes = list(field(orders, "indexes"))
    grant = field(orders, "grants")[0]

    out = []

    def add(label, value):
        for sql in _as_list(value):
            out.append((label, sql))

    add("create_schema", d.create_schema("core"))
    add("create_table(customer)", d.create_table(customer, customer_modes))
    add("create_table(orders)", d.create_table(orders, modes))
    add(
        "create_table(orders, no fk/idx)",
        d.create_table(orders, modes, foreign_keys=False, indexes=False),
    )
    add("drop_table", d.drop_table(orders))
    add("rename_table", d.rename_table(orders, "orders_v2"))

    for c in columns:
        name = field(c, "name")
        add("column_definition(" + name + ")", ["CREATE TABLE core.t_probe (" + d.column_definition(c) + ")"])
        add("add_column(" + name + ")", d.add_column(orders, c))
        add("alter_column_type(" + name + ")", d.alter_column_type(orders, c, old=c))
        add("alter_column_nullable(" + name + ")", d.alter_column_nullable(orders, c))
        add("alter_column_default(" + name + ")", d.alter_column_default(orders, c))
        add("comment_column(" + name + ")", d.comment_column(orders, c))

    # Toggle nullability and default to cover both branches.
    notes = by_name["notes"]
    amount = by_name["amount"]
    not_null_notes = mt.Column(name="notes", type="string", nullable=False)
    add("alter_column_nullable(not null)", d.alter_column_nullable(orders, not_null_notes))
    nullable_amount = mt.Column(name="amount", type="decimal(12,2)", nullable=True, default=None)
    add("alter_column_nullable(null)", d.alter_column_nullable(orders, nullable_amount))
    add("alter_column_default(drop)", d.alter_column_default(orders, nullable_amount))
    add("alter_column_default(set)", d.alter_column_default(orders, amount))
    add("alter_column_type(no old)", d.alter_column_type(orders, notes))

    add("drop_column", d.drop_column(orders, "notes"))
    add("rename_column", d.rename_column(orders, "notes", "remarks"))

    add("add_constraint(primary_key)", d.add_constraint(orders, "primary_key", pk, "native"))
    add("add_constraint(unique)", d.add_constraint(orders, "unique", uq, "native"))
    add("add_constraint(foreign_key)", d.add_constraint(orders, "foreign_key", fk, "native"))
    add("add_constraint(check)", d.add_constraint(orders, "check", ck, "native"))
    add("drop_constraint(primary_key)", d.drop_constraint(orders, "primary_key", "pk_orders"))
    add("drop_constraint(unique)", d.drop_constraint(orders, "unique", "uq_orders_code"))
    add("drop_constraint(foreign_key)", d.drop_constraint(orders, "foreign_key", "fk_orders_customer"))
    add("drop_constraint(check)", d.drop_constraint(orders, "check", "ck_orders_amount"))

    for i in indexes:
        add("create_index(" + field(i, "name") + ")", d.create_index(orders, i))
        add("drop_index(" + field(i, "name") + ")", d.drop_index(orders, field(i, "name")))

    add("comment_table", d.comment_table(orders))
    add("grant", d.grant(orders, grant))
    add("revoke", d.revoke(orders, grant))
    add("rebuild_table", d.rebuild_table(orders, orders, modes))

    return out


def test_every_rendered_ddl_statement_parses_as_oracle():
    statements = _collect_statements()
    assert statements, "no statements were rendered"

    labels = {label.split("(")[0] for label, _ in statements}
    for required in ("create_table", "add_column", "add_constraint", "grant", "revoke", "rebuild_table"):
        assert required in labels

    failures = []
    for label, sql in statements:
        assert isinstance(sql, str), label + " returned a non-string statement: " + repr(sql)
        try:
            sqlglot.parse_one(sql, read="oracle")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))

    assert not failures, "statements failed to parse as oracle:\n" + "\n".join(failures)


def test_create_table_includes_physical_options_identity_and_cascade():
    statements = _collect_statements()
    create = [sql for label, sql in statements if label == "create_table(orders)"]
    text = "\n".join(create)
    assert "GENERATED BY DEFAULT AS IDENTITY" in text
    assert "ON DELETE CASCADE" in text
    assert "PCTFREE 10" in text
    assert "COMPRESS" in text
    assert "TABLESPACE" in text
    for sql in create:
        sqlglot.parse_one(sql, read="oracle")