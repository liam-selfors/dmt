# hotdocs-criterion: sha256:48acc32d6eb5e6655ed55b35b2842f80f2d318dd0b15ffa65e3538d3f44bd925
"""AC-RS-006: every DDL statement the Redshift dialect renders parses with
sqlglot.parse_one(sql, read="redshift") without raising."""

import importlib.util
import os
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _make_dialect(quoting):
    return dialect_redshift.dialect(quoting=quoting)


def _pick_type(d, candidates):
    for text in candidates:
        try:
            rendered = d.render_type(text)
        except Exception:
            continue
        if isinstance(rendered, str) and rendered.upper() == "SUPER":
            return text
    return None


def _build(d, mt, sortkey_style):
    array_t = _pick_type(
        d, ["array<integer>", "array<int>", "array(integer)", "array"]
    )
    struct_t = _pick_type(
        d,
        [
            "struct<a: integer>",
            "struct<a:integer>",
            "struct<a integer>",
            "struct(a integer)",
            "struct",
        ],
    )
    assert array_t is not None, "no array logical type text renders to SUPER"
    assert struct_t is not None, "no struct logical type text renders to SUPER"

    Column = mt.Column
    cols = [
        Column(name="id", type="bigint", nullable=False, identity=True,
               description="Surrogate key"),
        Column(name="customer_id", type="bigint", nullable=False,
               description="The customer's id"),
        Column(name="c_string", type="string", default="'new'",
               description="plain string"),
        Column(name="c_string_n", type="string(100)"),
        Column(name="c_char", type="char(10)"),
        Column(name="c_smallint", type="smallint", default="0"),
        Column(name="c_integer", type="integer"),
        Column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
        Column(name="c_float32", type="float32"),
        Column(name="c_float64", type="float64"),
        Column(name="c_boolean", type="boolean", default="true"),
        Column(name="c_date", type="date", default="current_date"),
        Column(name="c_time", type="time"),
        Column(name="created_at", type="timestamp", default="current_timestamp"),
        Column(name="c_timestamp_tz", type="timestamp_tz"),
        Column(name="c_binary", type="binary"),
        Column(name="c_binary_n", type="binary(16)"),
        Column(name="c_json", type="json"),
        Column(name="c_uuid", type="uuid"),
        Column(name="c_array", type=array_t),
        Column(name="c_struct", type=struct_t),
        Column(name="c_geography", type="geography"),
    ]

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        description="Customers",
        columns=[
            Column(name="customer_id", type="bigint", nullable=False),
            Column(name="name", type="string(200)"),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )

    physical = {
        "diststyle": "key",
        "distkey": "customer_id",
        "sortkey": ["created_at", "id"],
        "sortkey_style": sortkey_style,
        "backup": False,
    }

    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="All orders, it's the fact table",
        columns=cols,
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        unique_keys=[
            mt.KeyConstraint(name="uq_orders_uuid", columns=["c_uuid"]),
            mt.KeyConstraint(name="uq_orders_cust_date",
                             columns=["customer_id", "c_date"]),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_amount", expression="amount >= 0")],
        physical={"redshift": physical},
        grants=[
            mt.Grant(privilege="select", to=["analyst", "reporter"]),
            mt.Grant(privilege="all", to=["admin"]),
        ],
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
    return manifest, customer, orders


def _modes(core, d, node):
    resolved = core.resolve_enforcement(node, d.capabilities)
    return field(resolved, "modes")


def _check_all(statements):
    failures = []
    for label, sql in statements:
        assert isinstance(sql, str), (label, sql)
        try:
            sqlglot.parse_one(sql, read="redshift")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))
    assert not failures, "statements failed to parse:\n" + "\n".join(failures)


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("sortkey_style", ["compound", "interleaved"])
def test_every_ddl_statement_parses_as_redshift(quoting, sortkey_style):
    d = _make_dialect(quoting)
    mt = _dependency("manifest-types")
    core = _dependency("dialect-core")

    manifest, customer, orders = _build(d, mt, sortkey_style)
    assert d.bind(manifest) is d

    assert d.validate_physical(orders.physical["redshift"]) == []

    caps = d.capabilities
    modes = _modes(core, d, orders)
    customer_modes = _modes(core, d, customer)

    out = []

    def add(label, result):
        assert isinstance(result, list), (label, result)
        assert result or label.startswith("optional"), (label, "no statements")
        for i, sql in enumerate(result):
            out.append((label + "[" + str(i) + "]", sql))

    add("create_schema", d.create_schema("core"))
    add("create_schema(db)", d.create_schema("core", database="analytics"))

    add("create_table(customer)", d.create_table(customer, customer_modes))
    create_orders = d.create_table(orders, modes)
    add("create_table(orders)", create_orders)
    add("create_table(orders, no fk)",
        d.create_table(orders, modes, foreign_keys=False, indexes=False))

    # The full CREATE TABLE actually carries the physical options.
    create_sql = next(s for s in create_orders if s.startswith("CREATE TABLE"))
    assert "DISTSTYLE KEY" in create_sql
    assert "BACKUP NO" in create_sql
    assert (sortkey_style.upper() + " SORTKEY") in create_sql
    assert "IDENTITY(1,1)" in create_sql

    add("drop_table", d.drop_table(orders))
    add("rename_table", d.rename_table(orders, "orders_v2"))

    for c in orders.columns:
        add("add_column(" + c.name + ")", d.add_column(orders, c))
    add("drop_column", d.drop_column(orders, "c_char"))
    if field(caps, "rename_column"):
        add("rename_column", d.rename_column(orders, "c_char", "c_char2"))

    if field(caps, "alter_type"):
        old_col = mt.Column(name="c_string_n", type="string(50)")
        new_col = mt.Column(name="c_string_n", type="string(100)")
        add("alter_column_type",
            d.alter_column_type(orders, new_col, old=old_col))

    alter_add = field(caps, "alter_add")
    kinds = [("primary_key", orders.primary_key)]
    kinds += [("unique", k) for k in orders.unique_keys]
    kinds += [("foreign_key", k) for k in orders.foreign_keys]
    kinds += [("check", k) for k in orders.checks]
    for kind, k in kinds:
        mode = modes[k.name]
        if mode in ("native", "informational") and alter_add[kind]:
            add("add_constraint(" + k.name + ")",
                d.add_constraint(orders, kind, k, mode))
        if field(caps, "drop_constraint"):
            add("drop_constraint(" + k.name + ")",
                d.drop_constraint(orders, kind, k.name))

    if field(caps, "indexes"):
        for i in orders.indexes:
            add("create_index", d.create_index(orders, i))

    if field(caps, "comments"):
        add("comment_table", d.comment_table(orders))
        for c in orders.columns:
            if c.description:
                add("comment_column(" + c.name + ")", d.comment_column(orders, c))

    if field(caps, "grants"):
        for g in orders.grants:
            add("grant(" + g.privilege + ")", d.grant(orders, g))
            add("revoke(" + g.privilege + ")", d.revoke(orders, g))

    old_orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False, identity=True),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="integer"),
        ],
        original_file_path="models/orders.yml",
    )
    add("rebuild_table", d.rebuild_table(old_orders, orders, modes))

    _check_all(out)