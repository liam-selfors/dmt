# hotdocs-criterion: sha256:f30ea82c3229ae297de5bd729082f23227582bffa761b3092607fc96f62bc5e7
"""AC-SNOW-008: every DDL statement the Snowflake dialect renders parses with
sqlglot read="snowflake" (R-SNOW-007)."""

import copy
import importlib.util
import sys
from pathlib import Path

import sqlglot

import dialect_snowflake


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
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_text, *, nullable=True, default=None, identity=False,
            description=""):
    return {
        "name": name,
        "type": type_text,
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
        "database": "analytics",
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


TYPE_COLUMNS = [
    ("c_string", "string"),
    ("c_string_n", "string(20)"),
    ("c_char", "char(3)"),
    ("c_smallint", "smallint"),
    ("c_integer", "integer"),
    ("c_bigint", "bigint"),
    ("c_decimal", "decimal(10,2)"),
    ("c_float32", "float32"),
    ("c_float64", "float64"),
    ("c_boolean", "boolean"),
    ("c_date", "date"),
    ("c_time", "time"),
    ("c_timestamp", "timestamp"),
    ("c_timestamp_tz", "timestamp_tz"),
    ("c_binary", "binary"),
    ("c_binary_n", "binary(16)"),
    ("c_json", "json"),
    ("c_uuid", "uuid"),
    ("c_array", "array<integer>"),
    ("c_struct", "struct<a:integer>"),
    ("c_geography", "geography"),
]


def _orders_dict(extra_column=False):
    columns = [
        _column("id", "bigint", nullable=False, identity=True,
                description="Surrogate key"),
        _column("order_code", "string(20)", nullable=False,
                description="Business key, it's unique"),
        _column("customer_id", "bigint", nullable=False),
        _column("amount", "decimal(10,2)", nullable=False, default="0"),
        _column("status", "string(10)", default="'new'"),
        _column("created_at", "timestamp", default="current_timestamp"),
        _column("is_active", "boolean", default="true"),
        _column("note", "string"),
    ]
    for name, type_text in TYPE_COLUMNS:
        columns.append(_column(name, type_text, description="Column " + name))
    if extra_column:
        columns.append(_column("added_later", "string(50)"))
    return _node(
        "entity.shop.orders",
        "orders",
        columns,
        description="All orders",
        primary_key={"name": "pk_orders", "columns": ["id"],
                     "enforcement": "informational"},
        unique_keys=[{"name": "uk_orders_code", "columns": ["order_code"],
                      "enforcement": "informational"}],
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "informational",
        }],
        checks=[{"name": "ck_orders_amount", "expression": "amount >= 0",
                 "enforcement": "native"}],
        physical={"snowflake": {
            "transient": True,
            "cluster_by": ["id", "created_at"],
            "data_retention_time_in_days": 1,
            "change_tracking": True,
            "rely_constraints": True,
        }},
        grants=[{"privilege": "select", "to": ["analyst", "reporter"]}],
    )


def _customer_dict():
    return _node(
        "entity.shop.customer",
        "customer",
        [_column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"],
                     "enforcement": "informational"},
    )


def _manifest_dict(orders):
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z",
                     "invocation_id": "00000000-0000-0000-0000-000000000000"},
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "snowflake",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "entity.shop.customer": _customer_dict(),
        },
    }


MODES = {
    "pk_orders": "informational",
    "uk_orders_code": "informational",
    "fk_orders_customer": "informational",
    "ck_orders_amount": "native",
}


def _statements(label, result):
    assert isinstance(result, list), label + " did not return a list: " + repr(result)
    return [(label, sql) for sql in result]


def test_ac_snow_008_every_ddl_statement_parses_with_sqlglot_snowflake():
    mt = _manifest_types()
    manifest = mt.manifest_from_dict(_manifest_dict(_orders_dict()))
    new_manifest = mt.manifest_from_dict(_manifest_dict(_orders_dict(extra_column=True)))
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    new_orders = field(new_manifest, "nodes")["entity.shop.orders"]

    d = dialect_snowflake.dialect()
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    columns = field(orders, "columns")
    pk = field(orders, "primary_key")
    uk = field(orders, "unique_keys")[0]
    fk = field(orders, "foreign_keys")[0]
    ck = field(orders, "checks")[0]
    grant = field(orders, "grants")[0]

    stmts = []
    stmts += _statements("create_schema", d.create_schema("core"))
    stmts += _statements("create_schema(database)",
                         d.create_schema("core", database="analytics"))
    stmts += _statements("create_table", d.create_table(orders, MODES))
    stmts += _statements("drop_table", d.drop_table(orders))
    stmts += _statements("rename_table", d.rename_table(orders, "orders_v2"))
    for c in columns:
        cname = field(c, "name")
        stmts += _statements("add_column " + cname, d.add_column(orders, c))
        stmts += _statements("alter_column_type " + cname,
                             d.alter_column_type(orders, c))
        stmts += _statements("comment_column " + cname, d.comment_column(orders, c))
    stmts += _statements("drop_column", d.drop_column(orders, "note"))
    stmts += _statements("rename_column", d.rename_column(orders, "note", "memo"))

    nullable_col = next(c for c in columns if field(c, "nullable"))
    not_null_col = next(c for c in columns if not field(c, "nullable"))
    stmts += _statements("alter_column_nullable (nullable)",
                         d.alter_column_nullable(orders, nullable_col))
    stmts += _statements("alter_column_nullable (not null)",
                         d.alter_column_nullable(orders, not_null_col))

    stmts += _statements("add_constraint primary_key",
                         d.add_constraint(orders, "primary_key", pk, "informational"))
    stmts += _statements("add_constraint unique",
                         d.add_constraint(orders, "unique", uk, "informational"))
    stmts += _statements("add_constraint foreign_key",
                         d.add_constraint(orders, "foreign_key", fk, "informational"))
    stmts += _statements("add_constraint check native",
                         d.add_constraint(orders, "check", ck, "native"))

    stmts += _statements("drop_constraint primary_key",
                         d.drop_constraint(orders, "primary_key", field(pk, "name")))
    stmts += _statements("drop_constraint unique",
                         d.drop_constraint(orders, "unique", field(uk, "name")))
    stmts += _statements("drop_constraint foreign_key",
                         d.drop_constraint(orders, "foreign_key", field(fk, "name")))
    stmts += _statements("drop_constraint check",
                         d.drop_constraint(orders, "check", field(ck, "name")))

    stmts += _statements("comment_table", d.comment_table(orders))
    stmts += _statements("grant", d.grant(orders, grant))
    stmts += _statements("revoke", d.revoke(orders, grant))
    stmts += _statements("rebuild_table",
                         d.rebuild_table(orders, new_orders, copy.deepcopy(MODES)))

    assert stmts, "no statements rendered"

    failures = []
    for label, sql in stmts:
        assert isinstance(sql, str), label + " returned a non-string: " + repr(sql)
        try:
            sqlglot.parse_one(sql, read="snowflake")
        except Exception as exc:  # noqa: BLE001 - report every failure
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))

    assert not failures, "statements failing to parse:\n" + "\n".join(failures)