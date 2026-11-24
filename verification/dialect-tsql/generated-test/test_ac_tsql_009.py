# hotdocs-criterion: sha256:29de2507e056bd5d6e70ea3c9fac6afead5e94af518f3a529f0a24205aeecf9c
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_tsql


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    for p in Path(dialect_tsql.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Manifest"):
        return existing
    gen = _gen_dir()
    assert gen is not None, "no gen directory above dialect_tsql"
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


VARIANT_TYPES = {
    "sqlserver": [
        "string", "string(100)", "string(5000)", "char(10)", "smallint", "integer",
        "bigint", "decimal(10,2)", "float32", "float64", "boolean", "date", "time",
        "timestamp", "timestamp_tz", "binary", "binary(16)", "json", "uuid", "geography",
    ],
    "synapse": [
        "string", "string(100)", "string(4000)", "char(10)", "smallint", "integer",
        "bigint", "decimal(10,2)", "float32", "float64", "boolean", "date", "time",
        "timestamp", "timestamp_tz", "binary", "binary(16)", "json", "uuid",
    ],
    "fabric": [
        "string", "string(100)", "string(8000)", "char(10)", "smallint", "integer",
        "bigint", "decimal(10,2)", "float32", "float64", "boolean", "date", "time",
        "timestamp", "binary", "binary(16)", "json", "uuid",
    ],
}

PHYSICAL = {
    "sqlserver": {"data_compression": "page"},
    "synapse": {
        "distribution": "hash",
        "distribution_column": "customer_id",
        "index": "clustered_columnstore",
    },
}

DEFAULTS_BY_TYPE = {
    "integer": "0",
    "boolean": "true",
    "date": "current_date",
    "timestamp": "current_timestamp",
    "string(100)": "'new'",
}


def _build(MT, variant, caps):
    identity_ok = bool(field(caps, "identity"))
    columns = [
        MT.Column(name="id", type="bigint", nullable=False, identity=identity_ok,
                  description="Surrogate key"),
        MT.Column(name="customer_id", type="bigint", nullable=False,
                  description="Customer reference"),
        MT.Column(name="code", type="string(100)", nullable=False,
                  description="Business code"),
    ]
    for i, t in enumerate(VARIANT_TYPES[variant]):
        columns.append(
            MT.Column(
                name="col_" + str(i),
                type=t,
                nullable=(i % 2 == 0),
                default=DEFAULTS_BY_TYPE.get(t),
                description="Column of type " + t + " with 'quote'",
            )
        )
    customer = MT.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        description="Customers",
        columns=[MT.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=MT.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )
    orders = MT.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders table",
        columns=columns,
        primary_key=MT.KeyConstraint(name="pk_orders", columns=["id"]),
        unique_keys=[MT.KeyConstraint(name="uq_orders_code", columns=["code"])],
        foreign_keys=[
            MT.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
            )
        ],
        indexes=[MT.Index(name="ix_orders_customer_id", columns=["customer_id"])],
        physical={k: dict(v) for k, v in PHYSICAL.items()},
        grants=[
            MT.Grant(privilege="select", to=["analyst"]),
            MT.Grant(privilege="all", to=["etl_role"]),
        ],
        original_file_path="models/orders.yml",
    )
    manifest = MT.Manifest(
        metadata=MT.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type=variant,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return manifest, orders


def _constraints(node):
    out = []
    pk = field(node, "primary_key")
    if pk is not None:
        out.append(("primary_key", pk))
    for k in field(node, "unique_keys"):
        out.append(("unique", k))
    for k in field(node, "foreign_keys"):
        out.append(("foreign_key", k))
    for k in field(node, "checks"):
        out.append(("check", k))
    return out


def _cap(caps, name, default=True):
    try:
        return field(caps, name)
    except (KeyError, AttributeError):
        return default


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("variant", ["sqlserver", "synapse", "fabric"])
def test_every_rendered_statement_parses_as_tsql(variant, quoting):
    import sqlglot

    d = dialect_tsql.dialect(variant, quoting=quoting)
    MT = _manifest_types()
    caps = field(d, "capabilities")
    manifest, node = _build(MT, variant, caps)
    d.bind(manifest)

    defaults = field(caps, "defaults")
    alter_add = field(caps, "alter_add")
    modes = {}
    for kind, k in _constraints(node):
        modes[field(k, "name")] = defaults[kind]

    statements = []

    def add(label, sqls):
        for s in sqls:
            statements.append((label, s))

    add("create_schema", d.create_schema("core"))
    add("create_table", d.create_table(node, modes))
    add("create_table_no_fk", d.create_table(node, modes, foreign_keys=False, indexes=False))
    add("drop_table", d.drop_table(node))
    if _cap(caps, "rename_table"):
        add("rename_table", d.rename_table(node, "orders_renamed"))

    for c in field(node, "columns"):
        add("add_column " + field(c, "name"), d.add_column(node, c))
        add("alter_column_default " + field(c, "name"), d.alter_column_default(node, c))
        if _cap(caps, "alter_type"):
            add("alter_column_type " + field(c, "name"), d.alter_column_type(node, c))
            add("alter_column_nullable " + field(c, "name"), d.alter_column_nullable(node, c))
        if _cap(caps, "comments"):
            add("comment_column " + field(c, "name"), d.comment_column(node, c))
    add("drop_column", d.drop_column(node, "col_0"))
    if _cap(caps, "rename_column"):
        add("rename_column", d.rename_column(node, "col_0", "col_zero"))

    for kind, k in _constraints(node):
        mode = modes[field(k, "name")]
        if mode == "test":
            continue
        if alter_add[kind]:
            add("add_constraint " + field(k, "name"), d.add_constraint(node, kind, k, mode))
        if _cap(caps, "drop_constraint"):
            add("drop_constraint " + field(k, "name"),
                d.drop_constraint(node, kind, field(k, "name")))

    if _cap(caps, "indexes"):
        for i in field(node, "indexes"):
            add("create_index", d.create_index(node, i))
            add("drop_index", d.drop_index(node, field(i, "name")))

    if _cap(caps, "comments"):
        add("comment_table", d.comment_table(node))

    if _cap(caps, "grants"):
        for g in field(node, "grants"):
            add("grant", d.grant(node, g))
            add("revoke", d.revoke(node, g))

    add("rebuild_table", d.rebuild_table(node, node, modes))

    assert statements, "no statements rendered"

    failures = []
    for label, sql in statements:
        if (
            variant in ("synapse", "fabric")
            and sql.lstrip().upper().startswith("CREATE TABLE")
            and "NOT ENFORCED" in sql
        ):
            continue
        try:
            sqlglot.parse_one(sql, read="tsql")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))

    assert not failures, "\n".join(failures)