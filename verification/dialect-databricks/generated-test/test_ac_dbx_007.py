# hotdocs-criterion: sha256:cf528e7a6866d19d02285d9100e76bc904819f2c578610bf0abf551f3f2530f6
"""AC-DBX-007: every DDL statement the Databricks dialect renders parses with
sqlglot read="databricks" (R-DBX-006)."""

import copy
import importlib.util
import os
import sys
from pathlib import Path

import pytest
import sqlglot

import dialect_databricks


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
        p for p in Path(dialect_databricks.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


SUPPORTED_TYPES = [
    ("c_string", "string"),
    ("c_string_n", "string(20)"),
    ("c_char_n", "char(3)"),
    ("c_uuid", "uuid"),
    ("c_smallint", "smallint"),
    ("c_integer", "integer"),
    ("c_bigint", "bigint"),
    ("c_decimal", "decimal(10,2)"),
    ("c_float32", "float32"),
    ("c_float64", "float64"),
    ("c_boolean", "boolean"),
    ("c_date", "date"),
    ("c_timestamp", "timestamp"),
    ("c_timestamp_tz", "timestamp_tz"),
    ("c_binary", "binary"),
    ("c_binary_n", "binary(16)"),
    ("c_json", "json"),
    ("c_array", "array<string>"),
    ("c_struct", "struct<a:integer>"),
]


def _build(mt, physical):
    Column = mt.Column
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        original_file_path="models/customer.yml",
    )

    columns = [
        Column(
            name="order_id",
            type="bigint",
            nullable=False,
            identity=True,
            description="Surrogate key",
        ),
        Column(name="customer_id", type="bigint", nullable=False,
               description="The customer's id"),
        Column(name="amount", type="decimal(12,2)", nullable=False, default="0",
               description="Line\nnet amount with a back\\slash"),
        Column(name="created_at", type="timestamp", default="current_timestamp"),
        Column(name="is_active", type="boolean", default="true"),
        Column(name="created_date", type="date", default="current_date"),
        Column(name="status", type="string", default="'new'",
               description="Order status"),
    ]
    for name, type_text in SUPPORTED_TYPES:
        columns.append(Column(name=name, type=type_text, description="Type " + type_text))

    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="All orders, it's the main fact",
        columns=columns,
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        unique_keys=[
            mt.KeyConstraint(name="uq_orders_status", columns=["order_id", "status"],
                             enforcement="auto")
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_amount", expression="amount >= 0",
                         enforcement="auto")],
        physical={"databricks": physical},
        grants=[
            mt.Grant(privilege="select", to=["analyst", "data-readers"]),
            mt.Grant(privilege="insert", to=["etl"]),
            mt.Grant(privilege="update", to=["etl"]),
            mt.Grant(privilege="delete", to=["etl"]),
            mt.Grant(privilege="all", to=["admin"]),
        ],
        original_file_path="models/orders.yml",
    )

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="databricks",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return manifest, orders, customer


MODES = {
    "pk_orders": "informational",
    "uq_orders_status": "test",
    "fk_orders_customer": "informational",
    "ck_orders_amount": "native",
}

PHYSICALS = [
    {
        "partitioned_by": ["created_date"],
        "location": "s3://bucket/it's/orders",
        "table_properties": {"owner.team": "sales", "quality": "gold"},
    },
    {
        "cluster_by": ["customer_id", "created_date"],
        "table_properties": {"a.b": "c"},
    },
    {"column_mapping": False},
]


def _cap(caps, *names):
    value = caps
    for name in names:
        value = field(value, name)
    return value


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("physical", PHYSICALS)
def test_every_rendered_ddl_statement_parses_as_databricks(quoting, physical):
    d = dialect_databricks.dialect(quoting=quoting)
    mt = _load_dependency("manifest-types")
    manifest, orders, customer = _build(mt, physical)
    d.bind(manifest)
    caps = field(d, "capabilities")

    statements = []

    def add(label, result):
        assert isinstance(result, list), label + " did not return a list"
        for sql in result:
            statements.append((label, sql))

    add("create_schema", d.create_schema("core"))
    add("create_schema(db)", d.create_schema("core", "main"))
    add("create_table(customer)", d.create_table(customer, {"pk_customer": "informational"}))
    add("create_table", d.create_table(orders, MODES))
    add("create_table(no fks)", d.create_table(orders, MODES, foreign_keys=False))
    add("drop_table", d.drop_table(orders))

    if _cap(caps, "rename_table"):
        add("rename_table", d.rename_table(orders, "orders_v2"))

    new_col = mt.Column(name="note", type="string", default="'none'",
                        description="A note's text")
    plain_col = mt.Column(name="extra_id", type="bigint", nullable=False)
    add("add_column", d.add_column(orders, new_col))
    add("add_column(plain)", d.add_column(orders, plain_col))
    add("drop_column", d.drop_column(orders, "status"))

    if _cap(caps, "rename_column"):
        add("rename_column", d.rename_column(orders, "status", "order_status"))

    cols = {c.name: c for c in orders.columns}
    if _cap(caps, "alter_type"):
        widened = copy.deepcopy(cols["c_integer"])
        widened.type = "bigint"
        add("alter_column_type", d.alter_column_type(orders, widened, old=cols["c_integer"]))

    not_null = copy.deepcopy(cols["c_string"])
    not_null.nullable = False
    add("alter_column_nullable(set)", d.alter_column_nullable(orders, not_null))
    add("alter_column_nullable(drop)", d.alter_column_nullable(orders, cols["c_string"]))
    add("alter_column_default(set)", d.alter_column_default(orders, cols["amount"]))
    add("alter_column_default(set ts)", d.alter_column_default(orders, cols["created_at"]))
    add("alter_column_default(drop)", d.alter_column_default(orders, cols["c_string"]))

    constraints = [
        ("primary_key", orders.primary_key, "pk_orders"),
        ("unique", orders.unique_keys[0], "uq_orders_status"),
        ("foreign_key", orders.foreign_keys[0], "fk_orders_customer"),
        ("check", orders.checks[0], "ck_orders_amount"),
    ]
    for kind, k, name in constraints:
        allowed_modes = _cap(caps, "modes", kind)
        if _cap(caps, "alter_add", kind) and allowed_modes:
            for mode in allowed_modes:
                add("add_constraint(" + kind + "," + mode + ")",
                    d.add_constraint(orders, kind, k, mode))
        if _cap(caps, "drop_constraint") and allowed_modes:
            add("drop_constraint(" + kind + ")", d.drop_constraint(orders, kind, name))

    if _cap(caps, "indexes"):
        idx = mt.Index(name="ix_orders_customer", columns=["customer_id"], unique=False)
        add("create_index", d.create_index(orders, idx))
        add("drop_index", d.drop_index(orders, "ix_orders_customer"))

    if _cap(caps, "comments"):
        add("comment_table", d.comment_table(orders))
        for c in orders.columns:
            add("comment_column(" + c.name + ")", d.comment_column(orders, c))

    if _cap(caps, "grants"):
        for g in orders.grants:
            add("grant(" + g.privilege + ")", d.grant(orders, g))
            add("revoke(" + g.privilege + ")", d.revoke(orders, g))

    rebuilt = copy.deepcopy(orders)
    rebuilt.columns.append(mt.Column(name="rebuilt_flag", type="boolean", default="false"))
    add("rebuild_table", d.rebuild_table(orders, rebuilt, MODES))

    assert statements, "no statements were rendered"

    failures = []
    for label, sql in statements:
        assert isinstance(sql, str), label + " returned a non-string statement"
        try:
            sqlglot.parse_one(sql, read="databricks")
        except Exception as exc:  # noqa: BLE001 - any raise is a failure
            failures.append(label + ": " + repr(sql) + " -> " + type(exc).__name__ + ": " + str(exc))

    assert not failures, "statements failed to parse:\n" + "\n".join(failures)