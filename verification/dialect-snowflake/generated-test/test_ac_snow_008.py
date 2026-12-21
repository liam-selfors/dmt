# hotdocs-criterion: sha256:b523110a520831b989bd88caf52fae0f92b23e68cd3ce4624571b12fa0ed4017
"""AC-SNOW-008: every DDL statement the Snowflake dialect renders parses with
sqlglot read="snowflake" without raising (R-SNOW-007)."""

import copy
import importlib.util
import sys
from pathlib import Path

import sqlglot

import dialect_snowflake


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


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


def _node(unique_id, name, columns, **overrides):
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
    node.update(overrides)
    return node


def _first_renderable(d, candidates):
    for text in candidates:
        try:
            d.render_type(text)
            return text
        except Exception:
            continue
    raise AssertionError("no candidate type text renders: " + repr(candidates))


def test_every_ddl_statement_parses_with_sqlglot_snowflake():
    manifest_types = _load_dependency("manifest-types")
    d = dialect_snowflake.dialect()

    array_type = _first_renderable(d, ["array<string>", "array<bigint>"])
    struct_type = _first_renderable(
        d,
        ["struct<a:bigint>", "struct<a: bigint>", "struct<a bigint>",
         "struct<a:bigint,b:string>"],
    )

    columns = [
        _column("id", "bigint", nullable=False, identity=True,
                description="Surrogate id"),
        _column("customer_id", "bigint", nullable=False,
                description="Customer reference"),
        _column("code", "string(20)", nullable=False, description="Order code"),
        _column("note", "string", description="Free text"),
        _column("status_flag", "char(1)", default="'N'"),
        _column("qty_small", "smallint", default="0"),
        _column("qty", "integer", default="1"),
        _column("amount", "decimal(12,2)", nullable=False,
                description="Order amount"),
        _column("ratio32", "float32"),
        _column("ratio64", "float64"),
        _column("is_paid", "boolean", default="false"),
        _column("order_date", "date", default="current_date"),
        _column("order_time", "time"),
        _column("created_at", "timestamp", default="current_timestamp"),
        _column("created_at_tz", "timestamp_tz"),
        _column("payload_bin", "binary"),
        _column("payload_bin16", "binary(16)"),
        _column("attrs", "json"),
        _column("ext_id", "uuid"),
        _column("tag_list", array_type),
        _column("shape", struct_type),
        _column("location", "geography"),
    ]

    orders = _node(
        "entity.shop.orders",
        "orders",
        columns,
        description="All customer orders",
        primary_key={"name": "pk_orders", "columns": ["id"],
                     "enforcement": "informational"},
        unique_keys=[{"name": "uq_orders_code", "columns": ["code"],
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
            "cluster_by": ["customer_id", "order_date"],
            "data_retention_time_in_days": 7,
            "change_tracking": True,
            "rely_constraints": True,
        }},
        grants=[{"privilege": "select", "to": ["analyst", "reporter"]}],
    )

    customer = _node(
        "entity.shop.customer",
        "customer",
        [_column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"],
                     "enforcement": "informational"},
    )

    manifest_dict = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0a1",
                     "generated_at": "2026-11-16T10:00:00Z",
                     "invocation_id": "test"},
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "snowflake",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": orders,
                  "entity.shop.customer": customer},
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)
    d = d.bind(manifest) or d

    node = field(manifest, "nodes")["entity.shop.orders"]
    node_columns = list(field(node, "columns"))
    col_by_name = {field(c, "name"): c for c in node_columns}

    modes = {
        "pk_orders": "informational",
        "uq_orders_code": "informational",
        "fk_orders_customer": "informational",
        "ck_orders_amount": "native",
    }

    rendered = []

    def add(label, statements):
        assert isinstance(statements, list), label + " did not return a list"
        assert statements, label + " returned no statements"
        for s in statements:
            rendered.append((label, s))

    add("create_schema", d.create_schema("core"))
    add("create_schema(database)", d.create_schema("core", database="analytics"))
    add("create_table", d.create_table(node, modes))
    add("drop_table", d.drop_table(node))
    add("rename_table", d.rename_table(node, "orders_v2"))

    new_col = manifest_types.Column(name="extra_note", type="string(50)",
                                    description="Added later")
    add("add_column", d.add_column(node, new_col))
    for c in node_columns:
        add("add_column " + field(c, "name"), d.add_column(node, c))

    add("drop_column", d.drop_column(node, "note"))
    add("rename_column", d.rename_column(node, "note", "remark"))

    old_code = col_by_name["code"]
    widened = copy.deepcopy(old_code)
    widened.type = "string(40)"
    add("alter_column_type", d.alter_column_type(node, widened, old=old_code))
    old_amount = col_by_name["amount"]
    wider_amount = copy.deepcopy(old_amount)
    wider_amount.type = "decimal(18,2)"
    add("alter_column_type amount",
        d.alter_column_type(node, wider_amount, old=old_amount))

    add("alter_column_nullable not null",
        d.alter_column_nullable(node, col_by_name["code"]))
    add("alter_column_nullable null",
        d.alter_column_nullable(node, col_by_name["note"]))

    pk = field(node, "primary_key")
    uq = field(node, "unique_keys")[0]
    fk = field(node, "foreign_keys")[0]
    ck = field(node, "checks")[0]
    add("add_constraint primary_key",
        d.add_constraint(node, "primary_key", pk, "informational"))
    add("add_constraint unique",
        d.add_constraint(node, "unique", uq, "informational"))
    add("add_constraint foreign_key",
        d.add_constraint(node, "foreign_key", fk, "informational"))
    add("add_constraint check",
        d.add_constraint(node, "check", ck, "native"))

    add("drop_constraint primary_key",
        d.drop_constraint(node, "primary_key", "pk_orders"))
    add("drop_constraint unique",
        d.drop_constraint(node, "unique", "uq_orders_code"))
    add("drop_constraint foreign_key",
        d.drop_constraint(node, "foreign_key", "fk_orders_customer"))
    add("drop_constraint check",
        d.drop_constraint(node, "check", "ck_orders_amount"))

    add("comment_table", d.comment_table(node))
    for c in node_columns:
        if field(c, "description"):
            add("comment_column " + field(c, "name"), d.comment_column(node, c))

    g = field(node, "grants")[0]
    add("grant", d.grant(node, g))
    add("revoke", d.revoke(node, g))

    new_node = copy.deepcopy(node)
    new_node.columns = list(new_node.columns) + [new_col]
    add("rebuild_table", d.rebuild_table(node, new_node, modes))

    failures = []
    for label, sql in rendered:
        assert isinstance(sql, str), label + " returned a non-string statement"
        try:
            sqlglot.parse_one(sql, read="snowflake")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))

    assert not failures, "statements failed to parse:\n" + "\n".join(failures)