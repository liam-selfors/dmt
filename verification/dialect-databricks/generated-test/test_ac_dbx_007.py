# hotdocs-criterion: sha256:9b3cba99caa08b5113163ddbfc0502ffe8124ff04864f051acb45ed4c6d85f92
import importlib.util
import sys
from pathlib import Path

import sqlglot

import dialect_databricks


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_databricks.__file__).resolve().parents if p.name == "gen")


def _load_manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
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


def _node(unique_id, name, schema, columns, **extra):
    node = {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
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
        "entity.shop.customer",
        "customer",
        "core",
        [_column("customer_id", "bigint", nullable=False, description="Customer key")],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )
    columns = [
        _column("order_id", "bigint", nullable=False, identity=True,
                description="Surrogate key, it's generated"),
        _column("customer_id", "bigint", nullable=False, description="Customer reference"),
        _column("order_ref", "string(20)", nullable=False, description="Business key"),
        _column("note", "string", description="Free text with a back\\slash and 'quotes'"),
        _column("currency", "char(3)", default="'EUR'", description="ISO currency"),
        _column("token", "uuid"),
        _column("line_count", "smallint", default="0"),
        _column("quantity", "integer", default="1"),
        _column("amount", "decimal(10,2)", nullable=False, description="Order amount"),
        _column("ratio32", "float32"),
        _column("ratio64", "float64"),
        _column("is_paid", "boolean", default="false"),
        _column("order_date", "date", default="current_date"),
        _column("created_at", "timestamp", default="current_timestamp"),
        _column("created_at_tz", "timestamp_tz"),
        _column("blob", "binary"),
        _column("hash", "binary(16)"),
        _column("payload", "json"),
        _column("tags_list", "array<integer>"),
        _column("attrs", "struct<a:integer>"),
    ]
    orders = _node(
        "entity.shop.orders",
        "orders",
        "sales",
        columns,
        description="Customer orders, it's the fact table",
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_orders_ref", "columns": ["order_ref"], "enforcement": "auto"}],
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "auto"}],
        physical={"databricks": {
            "partitioned_by": ["order_date"],
            "location": "s3://bucket/orders",
            "table_properties": {"delta.appendOnly": "false", "owner.team": "sales"},
        }},
        grants=[
            {"privilege": "select", "to": ["analyst", "reporting"]},
            {"privilege": "insert", "to": ["loader"]},
            {"privilege": "update", "to": ["loader"]},
            {"privilege": "delete", "to": ["loader"]},
            {"privilege": "all", "to": ["admin"]},
        ],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "databricks",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


def _cap(caps, name, kind=None):
    value = field(caps, name)
    if kind is not None:
        value = value[kind] if isinstance(value, dict) else getattr(value, kind)
    return bool(value)


def test_every_rendered_ddl_statement_parses_with_sqlglot_databricks():
    mt = _load_manifest_types()
    manifest = mt.manifest_from_dict(_manifest_dict())
    rebuild_new_manifest = mt.manifest_from_dict(_manifest_dict())

    d = dialect_databricks.dialect()
    d.bind(manifest)
    caps = field(d, "capabilities")

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    new_orders = field(rebuild_new_manifest, "nodes")["entity.shop.orders"]

    modes = {
        "pk_orders": "informational",
        "uq_orders_ref": "test",
        "fk_orders_customer": "informational",
        "ck_orders_amount": "native",
    }

    columns = list(field(orders, "columns"))
    pk = field(orders, "primary_key")
    uq = field(orders, "unique_keys")[0]
    fk = field(orders, "foreign_keys")[0]
    ck = field(orders, "checks")[0]

    produced = []

    def add(label, statements):
        statements = list(statements)
        for s in statements:
            produced.append((label, s))

    add("create_schema", d.create_schema("sales"))
    add("create_schema(database)", d.create_schema("sales", "main"))
    add("create_table", d.create_table(orders, modes))
    add("create_table(no fks)", d.create_table(orders, modes, foreign_keys=False))
    add("drop_table", d.drop_table(orders))
    if _cap(caps, "rename_table"):
        add("rename_table", d.rename_table(orders, "orders_v2"))
    for c in columns:
        cname = field(c, "name")
        add("add_column " + cname, d.add_column(orders, c))
        add("alter_column_nullable " + cname, d.alter_column_nullable(orders, c))
        add("alter_column_default " + cname, d.alter_column_default(orders, c))
        if _cap(caps, "alter_type"):
            add("alter_column_type " + cname, d.alter_column_type(orders, c))
        if _cap(caps, "comments"):
            add("comment_column " + cname, d.comment_column(orders, c))
    add("drop_column", d.drop_column(orders, "note"))
    if _cap(caps, "rename_column"):
        add("rename_column", d.rename_column(orders, "note", "remark"))
    if _cap(caps, "comments"):
        add("comment_table", d.comment_table(orders))

    for kind, k in (("primary_key", pk), ("unique", uq), ("foreign_key", fk), ("check", ck)):
        allowed_modes = field(caps, "modes")
        allowed_modes = allowed_modes[kind] if isinstance(allowed_modes, dict) else getattr(allowed_modes, kind)
        if _cap(caps, "alter_add", kind):
            for m in allowed_modes:
                add("add_constraint " + kind + " " + m, d.add_constraint(orders, kind, k, m))
        if _cap(caps, "drop_constraint"):
            add("drop_constraint " + kind, d.drop_constraint(orders, kind, field(k, "name")))

    if _cap(caps, "grants"):
        for g in field(orders, "grants"):
            add("grant " + str(field(g, "privilege")), d.grant(orders, g))
            add("revoke " + str(field(g, "privilege")), d.revoke(orders, g))

    add("rebuild_table", d.rebuild_table(orders, new_orders, modes))

    assert produced, "no statements were rendered"

    failures = []
    for label, sql in produced:
        assert isinstance(sql, str), label + " returned a non-string statement: " + repr(sql)
        try:
            sqlglot.parse_one(sql, read="databricks")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + type(exc).__name__ + ": " + str(exc))

    assert not failures, "statements failed to parse:\n" + "\n".join(failures)