# hotdocs-criterion: sha256:5814a05772a1b4fc848e5d1457b94e3ddc19ba155f0586c83a0d1c78b3406083
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _column(mt, name, type_text, **kw):
    args = dict(
        name=name,
        type=type_text,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    args.update(kw)
    return mt.Column(**args)


def _node(mt, name, columns, **kw):
    args = dict(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database="analytics",
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )
    args.update(kw)
    return mt.Node(**args)


def _pick_type(d, candidates):
    for cand in candidates:
        try:
            d.render_type(cand)
            return cand
        except Exception:
            continue
    return candidates[0]


def _build(mt, d):
    array_type = _pick_type(d, ["array<string>", "array<integer>", "array<bigint>"])
    struct_type = _pick_type(
        d,
        [
            "struct<a:integer>",
            "struct<a: integer>",
            "struct<a integer>",
            "struct<a:string>",
        ],
    )
    columns = [
        _column(mt, "id", "bigint", nullable=False, identity=True,
                description="Surrogate key"),
        _column(mt, "customer_id", "bigint", nullable=False,
                description="Customer's id"),
        _column(mt, "code", "string(20)", nullable=False,
                description="Order code with 'quotes'"),
        _column(mt, "note", "string"),
        _column(mt, "ccy", "char(3)"),
        _column(mt, "qty_small", "smallint", default="0"),
        _column(mt, "qty", "integer"),
        _column(mt, "amount", "decimal(10,2)", default="0"),
        _column(mt, "ratio32", "float32"),
        _column(mt, "ratio64", "float64"),
        _column(mt, "is_paid", "boolean", default="false"),
        _column(mt, "is_active", "boolean", default="true"),
        _column(mt, "order_date", "date", default="current_date"),
        _column(mt, "order_time", "time"),
        _column(mt, "created_at", "timestamp", nullable=False,
                default="current_timestamp"),
        _column(mt, "created_at_tz", "timestamp_tz"),
        _column(mt, "blob", "binary"),
        _column(mt, "blob16", "binary(16)"),
        _column(mt, "payload", "json"),
        _column(mt, "ext_id", "uuid"),
        _column(mt, "tags_arr", array_type),
        _column(mt, "attrs", struct_type),
        _column(mt, "geo", "geography"),
        _column(mt, "status", "string(10)", default="'new'"),
    ]
    customer = _node(
        mt,
        "customer",
        [_column(mt, "customer_id", "bigint", nullable=False)],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
    )
    orders = _node(
        mt,
        "orders",
        columns,
        description="All orders, one row per order",
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["id"], enforcement="auto"
        ),
        unique_keys=[
            mt.KeyConstraint(name="uq_orders_code", columns=["code"],
                             enforcement="auto")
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
        checks=[mt.Check(name="ck_orders_1", expression="amount >= 0",
                         enforcement="auto")],
        physical={
            "snowflake": {
                "transient": True,
                "cluster_by": ["order_date", "customer_id"],
                "data_retention_time_in_days": 7,
                "change_tracking": True,
                "rely_constraints": True,
            }
        },
        grants=[
            mt.Grant(privilege="select", to=["analyst", "reporter"]),
            mt.Grant(privilege="all", to=["admin"]),
        ],
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return manifest, orders, customer


def _copy_node(node, **changes):
    if dataclasses.is_dataclass(node):
        return dataclasses.replace(node, **changes)
    new = dict(node)
    new.update(changes)
    return new


MODES = {
    "pk_orders": "informational",
    "uq_orders_code": "informational",
    "fk_orders_customer": "informational",
    "ck_orders_1": "test",
}


def _collect(mt):
    d = dialect_snowflake.dialect()
    manifest, orders, _customer = _build(mt, d)
    d.bind(manifest)
    out = []

    def add(label, stmts):
        assert isinstance(stmts, list), label + " did not return a list"
        for s in stmts:
            out.append((label, s))

    cols = {field(c, "name"): c for c in field(orders, "columns")}

    add("create_schema", d.create_schema("core"))
    add("create_schema(db)", d.create_schema("core", database="analytics"))
    add("create_table", d.create_table(orders, MODES))
    add("drop_table", d.drop_table(orders))
    add("rename_table", d.rename_table(orders, "orders_v2"))

    extra = [
        _column(mt, "new_id", "bigint", nullable=False, identity=True),
        _column(mt, "new_flag", "boolean", nullable=False, default="true"),
        _column(mt, "new_ts", "timestamp", default="current_timestamp"),
    ]
    for c in list(field(orders, "columns")) + extra:
        add("add_column(" + field(c, "name") + ")", d.add_column(orders, c))

    add("drop_column", d.drop_column(orders, "status"))
    add("rename_column", d.rename_column(orders, "status", "state"))

    old_code = cols["code"]
    new_code = _column(mt, "code", "string(50)", nullable=False)
    add("alter_column_type", d.alter_column_type(orders, new_code, old=old_code))

    add("alter_column_nullable(drop)",
        d.alter_column_nullable(orders, _column(mt, "code", "string(20)", nullable=True)))
    add("alter_column_nullable(set)",
        d.alter_column_nullable(orders, _column(mt, "note", "string", nullable=False)))

    add("add_constraint(pk)",
        d.add_constraint(orders, "primary_key", field(orders, "primary_key"),
                         "informational"))
    add("add_constraint(unique)",
        d.add_constraint(orders, "unique", field(orders, "unique_keys")[0],
                         "informational"))
    add("add_constraint(fk)",
        d.add_constraint(orders, "foreign_key", field(orders, "foreign_keys")[0],
                         "informational"))

    add("drop_constraint(pk)", d.drop_constraint(orders, "primary_key", "pk_orders"))
    add("drop_constraint(unique)",
        d.drop_constraint(orders, "unique", "uq_orders_code"))
    add("drop_constraint(fk)",
        d.drop_constraint(orders, "foreign_key", "fk_orders_customer"))

    add("comment_table", d.comment_table(orders))
    for c in field(orders, "columns"):
        add("comment_column(" + field(c, "name") + ")", d.comment_column(orders, c))

    for g in field(orders, "grants"):
        add("grant", d.grant(orders, g))
        add("revoke", d.revoke(orders, g))

    new_columns = list(field(orders, "columns")) + [_column(mt, "extra_col", "string(5)")]
    new_orders = _copy_node(orders, columns=new_columns)
    add("rebuild_table", d.rebuild_table(orders, new_orders, MODES))

    return out


def test_every_rendered_ddl_statement_parses_with_sqlglot_snowflake():
    sqlglot = pytest.importorskip("sqlglot")
    mt = _load_dep("manifest-types")
    statements = _collect(mt)
    labels = {label.split("(")[0] for label, _ in statements}
    for required in (
        "create_schema", "create_table", "drop_table", "rename_table",
        "add_column", "drop_column", "rename_column", "alter_column_type",
        "alter_column_nullable", "add_constraint", "drop_constraint",
        "comment_table", "comment_column", "grant", "revoke", "rebuild_table",
    ):
        assert required in labels, required + " rendered no statement"

    failures = []
    for label, sql in statements:
        assert isinstance(sql, str), label + " returned a non-string statement"
        try:
            sqlglot.parse_one(sql, read="snowflake")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))
    assert not failures, "\n".join(failures)