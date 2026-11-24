# hotdocs-criterion: sha256:b8a624371ddbacfcd3cbebc641714137c9002a2d7a0fbe9948b8c956c4ef85a7
"""AC-RS-006: every DDL statement the Redshift dialect renders parses with
sqlglot read="redshift" without raising (R-RS-006)."""

import copy
import importlib.util
import sys
from pathlib import Path

import pytest
import sqlglot

import dialect_redshift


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
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
    )


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        path = base / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), module_name)


ARRAY_CANDIDATES = ["array<integer>", "array<int>", "array(integer)", "array<bigint>"]
STRUCT_CANDIDATES = [
    "struct<a: integer>",
    "struct<a integer>",
    "struct<a:integer>",
    "struct<a: bigint>",
]


def _pick_type(d, candidates):
    for text in candidates:
        try:
            rendered = d.render_type(text)
        except Exception:
            continue
        if isinstance(rendered, str) and rendered.strip().upper() == "SUPER":
            return text
    return None


PHYSICAL_VARIANTS = [
    {
        "diststyle": "key",
        "distkey": "customer_id",
        "sortkey": ["order_date", "customer_id"],
        "sortkey_style": "interleaved",
        "backup": False,
    },
    {
        "diststyle": "key",
        "distkey": "customer_id",
        "sortkey": ["order_date"],
        "sortkey_style": "compound",
        "backup": False,
    },
    {
        "distkey": "customer_id",
        "sortkey": ["order_date", "id"],
        "backup": True,
    },
    {"diststyle": "auto", "sortkey": ["order_date"], "backup": False},
    {"diststyle": "even", "sortkey": ["id"], "sortkey_style": "compound"},
    {"diststyle": "all", "sortkey": ["id"], "sortkey_style": "interleaved", "backup": False},
]


def _build(d, mt, physical):
    Column = mt.Column
    Node = mt.Node

    array_type = _pick_type(d, ARRAY_CANDIDATES)
    struct_type = _pick_type(d, STRUCT_CANDIDATES)
    assert array_type is not None, "no array logical type text renders to SUPER"
    assert struct_type is not None, "no struct logical type text renders to SUPER"

    def col(name, type_text, **kw):
        kw.setdefault("description", "")
        return Column(name=name, type=type_text, **kw)

    columns = [
        col("id", "bigint", nullable=False, identity=True, description="Surrogate key"),
        col("customer_id", "bigint", nullable=False, description="Customer's id"),
        col("order_date", "date", nullable=False, default="current_date"),
        col("c_string", "string", default="'new'", description="it's a string"),
        col("c_string_n", "string(20)"),
        col("c_char", "char(3)"),
        col("c_smallint", "smallint", default="0"),
        col("c_integer", "integer", default="42"),
        col("c_decimal", "decimal(10,2)", default="0.00"),
        col("c_float32", "float32"),
        col("c_float64", "float64"),
        col("c_boolean", "boolean", default="true"),
        col("c_time", "time"),
        col("c_timestamp", "timestamp", default="current_timestamp"),
        col("c_timestamp_tz", "timestamp_tz"),
        col("c_binary", "binary"),
        col("c_binary_n", "binary(16)"),
        col("c_json", "json"),
        col("c_uuid", "uuid"),
        col("c_array", array_type),
        col("c_struct", struct_type),
        col("c_geography", "geography"),
    ]

    customer = Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="Customers",
        columns=[col("customer_id", "bigint", nullable=False)],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        original_file_path="models/customer.yml",
    )

    orders = Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="All the shop's orders",
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="auto"),
        unique_keys=[
            mt.KeyConstraint(
                name="uq_orders_customer_date",
                columns=["customer_id", "order_date"],
                enforcement="auto",
            )
        ],
        foreign_keys=[
            mt.ForeignKey(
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
        ],
        checks=[mt.Check(name="ck_orders_1", expression="c_integer >= 0", enforcement="auto")],
        physical={"redshift": dict(physical)},
        grants=[mt.Grant(privilege="select", to=["analyst", "reporter"]),
                mt.Grant(privilege="all", to=["admin_role"])],
        original_file_path="models/orders.yml",
    )

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="redshift",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return orders, customer, manifest


def _modes():
    return {
        "pk_orders": "informational",
        "uq_orders_customer_date": "informational",
        "fk_orders_customer": "informational",
        "ck_orders_1": "test",
    }


def _render_all(d, mt, orders):
    caps = d.capabilities
    modes = _modes()
    statements = []

    def add(label, fn):
        result = fn()
        assert isinstance(result, list), label + " did not return a list"
        for sql in result:
            statements.append((label, sql))

    add("create_schema", lambda: d.create_schema("core"))
    add("create_schema(db)", lambda: d.create_schema("core", database="dev"))
    add("create_table", lambda: d.create_table(orders, modes))
    add("create_table(no fk)", lambda: d.create_table(orders, modes, foreign_keys=False, indexes=False))
    add("drop_table", lambda: d.drop_table(orders))
    if field(caps, "rename_table"):
        add("rename_table", lambda: d.rename_table(orders, "orders_v2"))

    new_col = mt.Column(name="c_added", type="string(50)", nullable=True,
                        default="'x'", description="added column")
    add("add_column", lambda: d.add_column(orders, new_col))
    add("drop_column", lambda: d.drop_column(orders, "c_char"))
    if field(caps, "rename_column"):
        add("rename_column", lambda: d.rename_column(orders, "c_string_n", "c_string_renamed"))
    if field(caps, "alter_type"):
        old = next(c for c in orders.columns if c.name == "c_string_n")
        widened = copy.deepcopy(old)
        widened.type = "string(100)"
        add("alter_column_type", lambda: d.alter_column_type(orders, widened, old=old))

    alter_add = field(caps, "alter_add")
    cap_modes = field(caps, "modes")
    for kind, k in [
        ("primary_key", orders.primary_key),
        ("unique", orders.unique_keys[0]),
        ("foreign_key", orders.foreign_keys[0]),
    ]:
        if field(alter_add, kind) if not isinstance(alter_add, dict) else alter_add[kind]:
            kind_modes = cap_modes[kind] if isinstance(cap_modes, dict) else getattr(cap_modes, kind)
            for m in kind_modes:
                add("add_constraint " + kind + " " + m,
                    lambda kind=kind, k=k, m=m: d.add_constraint(orders, kind, k, m))
    if field(caps, "drop_constraint"):
        add("drop_constraint pk", lambda: d.drop_constraint(orders, "primary_key", "pk_orders"))
        add("drop_constraint fk",
            lambda: d.drop_constraint(orders, "foreign_key", "fk_orders_customer"))

    if field(caps, "comments"):
        add("comment_table", lambda: d.comment_table(orders))
        for c in orders.columns:
            add("comment_column " + c.name, lambda c=c: d.comment_column(orders, c))

    if field(caps, "grants"):
        for g in orders.grants:
            add("grant", lambda g=g: d.grant(orders, g))
            add("revoke", lambda g=g: d.revoke(orders, g))

    if field(caps, "indexes"):
        for i in orders.indexes:
            add("create_index", lambda i=i: d.create_index(orders, i))

    new = copy.deepcopy(orders)
    new.columns = [c for c in new.columns if c.name != "c_char"]
    add("rebuild_table", lambda: d.rebuild_table(orders, new, modes))
    return statements


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("physical", PHYSICAL_VARIANTS)
def test_every_rendered_ddl_statement_parses_as_redshift(quoting, physical):
    d = dialect_redshift.dialect(quoting=quoting)
    mt = load_dep("manifest-types")
    orders, _customer, manifest = _build(d, mt, physical)
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    statements = _render_all(d, mt, orders)
    assert statements, "no statements rendered"
    assert any(sql.startswith("CREATE TABLE") for _, sql in statements)

    failures = []
    for label, sql in statements:
        try:
            sqlglot.parse_one(sql, read="redshift")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))
    assert not failures, "statements failing to parse:\n" + "\n".join(failures)