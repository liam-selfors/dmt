# hotdocs-criterion: sha256:0b01f4a2b41a0342973f3a83a813e2ddfb89e2e2c9d637a009aa5d505386ad5c
"""AC-BQ-008 (R-BQ-007): every DDL statement the BigQuery dialect renders
parses with sqlglot read="bigquery" without raising."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_bigquery


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_candidates():
    out = []
    here = Path(dialect_bigquery.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            out.append(p)
            break
    out.append(Path.cwd() / "gen")
    return out


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, "Column") and hasattr(existing, "Node"):
        return existing
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


TYPES = [
    ("c_string", "string"),
    ("c_string_n", "string(20)"),
    ("c_char", "char(3)"),
    ("c_smallint", "smallint"),
    ("c_integer", "integer"),
    ("c_bigint", "bigint"),
    ("c_decimal", "decimal(10,2)"),
    ("c_bigdecimal", "decimal(40,10)"),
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
    ("c_array", "array<bigint>"),
    ("c_struct", "struct<a:string,b:bigint>"),
    ("c_geography", "geography"),
]

DEFAULTS = {
    "c_string": "'n/a'",
    "c_bigint": "0",
    "c_boolean": "true",
    "c_timestamp_tz": "current_timestamp",
    "c_date": "current_date",
}

TRICKY_DESC = "It's a \"described\" column\\path\nsecond line\rend"


def make_column(mt, name, type_text, *, nullable=True, default=None, description=""):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=nullable,
        default=default,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def make_node(mt, name, columns, *, primary_key=None, foreign_keys=None, physical=None,
              grants=None, description="", database="proj"):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=database,
        schema="core",
        source_name=None,
        description=description,
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=foreign_keys or [],
        checks=[],
        indexes=[],
        physical=physical or {},
        grants=grants or [],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def build_fixture(mt):
    customer = make_node(
        mt,
        "customer",
        [
            make_column(mt, "customer_id", "bigint", nullable=False, description="Customer key"),
            make_column(mt, "customer_name", "string", description="Name"),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        description="Customers",
    )

    columns = [make_column(mt, "order_id", "bigint", nullable=False, description="Order key"),
               make_column(mt, "customer_id", "bigint", nullable=False, description="Customer")]
    for name, type_text in TYPES:
        columns.append(
            make_column(
                mt,
                name,
                type_text,
                nullable=True,
                default=DEFAULTS.get(name),
                description=TRICKY_DESC if name == "c_string" else "Column " + name,
            )
        )

    pk = mt.KeyConstraint(name="pk_orders", columns=["order_id"], enforcement="auto")
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["customer_id"],
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement="auto",
    )
    grants = [
        mt.Grant(privilege="select", to=["user:analyst@example.com", "group:readers@example.com"]),
        mt.Grant(privilege="insert", to=["serviceAccount:etl@proj.iam.gserviceaccount.com"]),
        mt.Grant(privilege="update", to=["user:writer@example.com"]),
        mt.Grant(privilege="delete", to=["user:writer@example.com"]),
        mt.Grant(privilege="all", to=["group:admins@example.com"]),
    ]
    physical = {
        "bigquery": {
            "partition_by": {"field": "c_date", "granularity": "day"},
            "cluster_by": ["customer_id", "c_string", "c_bigint", "c_boolean"],
            "require_partition_filter": True,
            "partition_expiration_days": 30,
            "labels": {"team": "data \"core\"", "env": "dev"},
        }
    }
    orders = make_node(
        mt,
        "orders",
        columns,
        primary_key=pk,
        foreign_keys=[fk],
        physical=physical,
        grants=grants,
        description="Orders table: it's \"important\"\nreally",
    )

    variants = []
    partition_variants = [
        ("p_ts_tz_hour", {"field": "c_timestamp_tz", "granularity": "hour"}),
        ("p_ts_month", {"field": "c_timestamp", "granularity": "month"}),
        ("p_date_year", {"field": "c_date", "granularity": "year"}),
        ("p_date_default", {"field": "c_date"}),
        ("p_range", {"field": "c_bigint", "range": {"start": 0, "end": 1000, "interval": 10}}),
    ]
    for vname, partition in partition_variants:
        vcols = [make_column(mt, n, t, description="d " + n) for n, t in TYPES]
        variants.append(
            make_node(
                mt,
                vname,
                vcols,
                physical={"bigquery": {"partition_by": partition, "cluster_by": ["c_string"]}},
                description="",
            )
        )

    nodes = {n.unique_id: n for n in [customer, orders] + variants}
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="bigquery",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )
    return manifest, customer, orders, pk, fk, variants


def collect_statements(mt, d, customer, orders, pk, fk, variants):
    caps = d.capabilities
    out = []

    def add(label, statements):
        assert isinstance(statements, list), label + " did not return a list"
        for s in statements:
            out.append((label, s))

    modes_orders = {"pk_orders": "informational", "fk_orders_customer": "informational"}
    modes_customer = {"pk_customer": "informational"}

    add("create_schema", d.create_schema("core"))
    add("create_schema(database)", d.create_schema("core", "proj"))

    add("create_table(customer)", d.create_table(customer, modes_customer))
    add("create_table(orders)", d.create_table(orders, modes_orders))
    add("create_table(orders, no fk)", d.create_table(orders, modes_orders, foreign_keys=False))
    for v in variants:
        add("create_table(" + v.name + ")", d.create_table(v, {}))

    add("drop_table", d.drop_table(orders))
    if field(caps, "rename_table"):
        add("rename_table", d.rename_table(orders, "orders_renamed"))

    new_col = make_column(mt, "c_added", "string(50)", nullable=True, description=TRICKY_DESC)
    add("add_column", d.add_column(orders, new_col))
    add("add_column(default)", d.add_column(
        orders, make_column(mt, "c_added2", "bigint", nullable=True, default="0")))
    add("drop_column", d.drop_column(orders, "c_string"))
    if field(caps, "rename_column"):
        add("rename_column", d.rename_column(orders, "c_string", "c_string2"))

    if field(caps, "alter_type"):
        old = make_column(mt, "c_decimal", "decimal(10,2)")
        new = make_column(mt, "c_decimal", "decimal(12,2)")
        add("alter_column_type", d.alter_column_type(orders, new, old=old))
        add("alter_column_type(no old)", d.alter_column_type(orders, new))

    add("alter_column_nullable", d.alter_column_nullable(
        orders, make_column(mt, "c_bigint", "bigint", nullable=True)))
    add("alter_column_default(set)", d.alter_column_default(
        orders, make_column(mt, "c_bigint", "bigint", default="1")))
    add("alter_column_default(drop)", d.alter_column_default(
        orders, make_column(mt, "c_bigint", "bigint", default=None)))

    alter_add = field(caps, "alter_add")
    cap_modes = field(caps, "modes")
    if field(alter_add, "primary_key") and "informational" in field(cap_modes, "primary_key"):
        add("add_constraint(pk)", d.add_constraint(orders, "primary_key", pk, "informational"))
    if field(alter_add, "foreign_key") and "informational" in field(cap_modes, "foreign_key"):
        add("add_constraint(fk)", d.add_constraint(orders, "foreign_key", fk, "informational"))

    if field(caps, "not_valid"):
        add("validate_constraint", d.validate_constraint(orders, "foreign_key", "fk_orders_customer"))

    if field(caps, "drop_constraint"):
        add("drop_constraint(pk)", d.drop_constraint(orders, "primary_key", "pk_orders"))
        add("drop_constraint(fk)", d.drop_constraint(orders, "foreign_key", "fk_orders_customer"))

    if field(caps, "comments"):
        add("comment_table", d.comment_table(orders))
        for c in orders.columns:
            add("comment_column(" + c.name + ")", d.comment_column(orders, c))

    if field(caps, "grants"):
        for g in orders.grants:
            add("grant(" + g.privilege + ")", d.grant(orders, g))
            add("revoke(" + g.privilege + ")", d.revoke(orders, g))

    old_orders = make_node(
        mt,
        "orders",
        [make_column(mt, "order_id", "bigint", nullable=False),
         make_column(mt, "customer_id", "bigint", nullable=False),
         make_column(mt, "c_string", "string")],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"], enforcement="auto"),
    )
    add("rebuild_table", d.rebuild_table(old_orders, orders, modes_orders))

    return out


@pytest.mark.parametrize("quoting", [False, True])
def test_every_rendered_ddl_statement_parses_as_bigquery(quoting):
    sqlglot = pytest.importorskip("sqlglot")
    d = dialect_bigquery.dialect(quoting=quoting)
    mt = load_dependency("manifest-types")

    manifest, customer, orders, pk, fk, variants = build_fixture(mt)
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    statements = collect_statements(mt, d, customer, orders, pk, fk, variants)
    assert statements, "no statements were rendered"

    failures = []
    for label, sql in statements:
        assert isinstance(sql, str), label + " returned a non-string statement"
        try:
            sqlglot.parse_one(sql, read="bigquery")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + type(exc).__name__ + ": " + str(exc))

    assert not failures, "statements failed to parse:\n" + "\n".join(failures)