# hotdocs-criterion: sha256:f3f9370e94e40a8b2f5b09fc9349b99af705a8c3687d240f2ce848304ba8d02f
"""AC-ORA-008: every statement the Oracle dialect renders parses with sqlglot read="oracle"."""

import copy
import importlib.util
import os
import sys
from pathlib import Path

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


def _manifest_types():
    gen = next(
        p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except (TypeError, OSError):
            pass
    return load_module(str(path), "manifest_types")


def _column(name, type_, *, nullable=True, default=None, identity=False, description=""):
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


def _node(unique_id, name, columns, **extra):
    node = {
        "unique_id": unique_id,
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


def _build_manifest():
    customer = _node(
        "entity.shop.customer",
        "customer",
        [
            _column("customer_id", "bigint", nullable=False, description="Customer key"),
            _column("customer_name", "string(200)"),
        ],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        description="Customers",
    )

    orders_columns = [
        _column("order_id", "bigint", nullable=False, identity=True, description="Surrogate key"),
        _column("customer_id", "bigint", nullable=True, description="The customer's id"),
        _column("order_code", "string(40)", nullable=False, description="Business key"),
        _column("notes", "string", description="Free text"),
        _column("long_text", "string(5000)"),
        _column("short_code", "char(10)"),
        _column("small_n", "smallint", default="0"),
        _column("int_n", "integer", default="42"),
        _column("big_n", "bigint"),
        _column("amount", "decimal(12,2)", default="0"),
        _column("ratio32", "float32"),
        _column("ratio64", "float64"),
        _column("is_active", "boolean", nullable=False, default="true", description="Active flag"),
        _column("is_deleted", "boolean", default="false"),
        _column("order_date", "date", default="current_date"),
        _column("created_at", "timestamp", nullable=False, default="current_timestamp"),
        _column("created_at_tz", "timestamp_tz"),
        _column("payload_bin", "binary"),
        _column("hash16", "binary(16)"),
        _column("big_raw", "binary(5000)"),
        _column("attrs", "json"),
        _column("external_id", "uuid"),
        _column("status", "string(20)", default="'new'", description="Order status"),
    ]

    orders = _node(
        "entity.shop.orders",
        "orders",
        orders_columns,
        description="Orders placed by customers",
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        unique_keys=[
            {"name": "uq_orders_code", "columns": ["order_code"], "enforcement": "auto"}
        ],
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["customer_id"],
                "on_delete": "cascade",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": True,
                "enforcement": "auto",
            }
        ],
        indexes=[
            {"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False},
            {"name": "ux_orders_ext", "columns": ["external_id"], "unique": True},
        ],
        physical={"oracle": {"tablespace": "users", "compress": True, "pctfree": 10}},
        grants=[{"privilege": "select", "to": ["analyst", "reporter"]}],
    )

    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "oracle",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    mt = _manifest_types()
    return mt.manifest_from_dict(manifest_dict)


def _collect(label, statements, out):
    assert statements is not None, label + " returned None"
    for sql in statements:
        assert isinstance(sql, str), label + " returned a non-string statement"
        out.append((label, sql))


def test_every_rendered_statement_parses_as_oracle():
    manifest = _build_manifest()
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    customer = nodes["entity.shop.customer"]

    d = dialect_oracle.dialect()
    d.bind(manifest)

    modes = {
        "pk_orders": "native",
        "uq_orders_code": "native",
        "fk_orders_customer": "native",
    }

    statements = []
    _collect("create_schema", d.create_schema("core"), statements)
    _collect("create_table(orders)", d.create_table(orders, modes), statements)
    _collect(
        "create_table(customer)",
        d.create_table(customer, {"pk_customer": "native"}),
        statements,
    )
    _collect(
        "create_table(no fk, no idx)",
        d.create_table(orders, modes, foreign_keys=False, indexes=False),
        statements,
    )
    _collect("drop_table", d.drop_table(orders), statements)
    _collect("rename_table", d.rename_table(orders, "orders_renamed"), statements)

    for col in field(orders, "columns"):
        cname = field(col, "name")
        _collect("add_column(" + cname + ")", d.add_column(orders, col), statements)
        _collect("drop_column(" + cname + ")", d.drop_column(orders, cname), statements)
        _collect(
            "rename_column(" + cname + ")",
            d.rename_column(orders, cname, cname + "_new"),
            statements,
        )
        if not field(col, "identity"):
            _collect(
                "alter_column_type(" + cname + ")",
                d.alter_column_type(orders, col),
                statements,
            )
            _collect(
                "alter_column_type(" + cname + ", old)",
                d.alter_column_type(orders, col, old=copy.deepcopy(col)),
                statements,
            )
        _collect(
            "alter_column_nullable(" + cname + ")",
            d.alter_column_nullable(orders, col),
            statements,
        )
        flipped = copy.deepcopy(col)
        flipped.nullable = not field(col, "nullable")
        _collect(
            "alter_column_nullable(" + cname + ", flipped)",
            d.alter_column_nullable(orders, flipped),
            statements,
        )
        if not field(col, "identity"):
            _collect(
                "alter_column_default(" + cname + ")",
                d.alter_column_default(orders, col),
                statements,
            )
            no_default = copy.deepcopy(col)
            no_default.default = None
            _collect(
                "alter_column_default(" + cname + ", none)",
                d.alter_column_default(orders, no_default),
                statements,
            )
        _collect(
            "comment_column(" + cname + ")",
            d.comment_column(orders, col),
            statements,
        )

    pk = field(orders, "primary_key")
    _collect("add_constraint(pk)", d.add_constraint(orders, "primary_key", pk, "native"), statements)
    _collect(
        "drop_constraint(pk)",
        d.drop_constraint(orders, "primary_key", field(pk, "name")),
        statements,
    )
    for uk in field(orders, "unique_keys"):
        _collect("add_constraint(unique)", d.add_constraint(orders, "unique", uk, "native"), statements)
        _collect(
            "drop_constraint(unique)",
            d.drop_constraint(orders, "unique", field(uk, "name")),
            statements,
        )
    for fk in field(orders, "foreign_keys"):
        _collect(
            "add_constraint(foreign_key)",
            d.add_constraint(orders, "foreign_key", fk, "native"),
            statements,
        )
        _collect(
            "drop_constraint(foreign_key)",
            d.drop_constraint(orders, "foreign_key", field(fk, "name")),
            statements,
        )

    for ix in field(orders, "indexes"):
        _collect("create_index(" + field(ix, "name") + ")", d.create_index(orders, ix), statements)
        _collect(
            "drop_index(" + field(ix, "name") + ")",
            d.drop_index(orders, field(ix, "name")),
            statements,
        )

    _collect("comment_table", d.comment_table(orders), statements)
    for g in field(orders, "grants"):
        _collect("grant", d.grant(orders, g), statements)
        _collect("revoke", d.revoke(orders, g), statements)

    new_orders = copy.deepcopy(orders)
    extra = copy.deepcopy(field(orders, "columns")[3])
    extra.name = "extra_notes"
    new_orders.columns.append(extra)
    _collect("rebuild_table", d.rebuild_table(orders, new_orders, modes), statements)

    rendered_text = "\n".join(sql for _, sql in statements)
    assert any(sql.startswith("CREATE TABLE") for _, sql in statements)
    assert "ON DELETE CASCADE" in rendered_text
    assert "GENERATED BY DEFAULT AS IDENTITY" in rendered_text
    assert "TABLESPACE" in rendered_text
    assert any(sql.startswith("GRANT") for _, sql in statements)

    failures = []
    for label, sql in statements:
        try:
            sqlglot.parse_one(sql, read="oracle")
        except Exception as exc:  # noqa: BLE001 - any raise is a failure
            failures.append(label + ": " + repr(sql) + " -> " + type(exc).__name__ + ": " + str(exc))

    assert not failures, "statements failing to parse as oracle:\n" + "\n".join(failures)