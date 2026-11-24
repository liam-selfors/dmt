# hotdocs-criterion: sha256:301b6d04a1906a36dcbc0dac112e8770d4cf1cd902ac907d44d4994acfeb92dd
import importlib.util
import os
import sys
from pathlib import Path

import pytest
import sqlglot

import dialect_bigquery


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
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _mt():
    return _load_dependency("manifest-types")


def _column(mt, name, type_, **kw):
    return mt.Column(name=name, type=type_, **kw)


def _node(mt, name, columns, *, primary_key=None, foreign_keys=None, physical=None,
          grants=None, description=""):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database="proj",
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


def _grants(mt):
    return [
        mt.Grant(privilege="select", to=["user:analyst@example.com", "group:readers@example.com"]),
        mt.Grant(privilege="insert", to=["serviceAccount:loader@example.iam.gserviceaccount.com"]),
        mt.Grant(privilege="update", to=["user:editor@example.com"]),
        mt.Grant(privilege="delete", to=["user:editor@example.com"]),
        mt.Grant(privilege="all", to=["group:admins@example.com"]),
    ]


def _build(mt):
    customer = _node(
        mt,
        "customer",
        [
            _column(mt, "customer_id", "bigint", nullable=False, description="Customer key"),
            _column(mt, "signup_date", "date", nullable=False, default="current_date",
                    description="Signup day"),
            _column(mt, "name", "string", description="It's the customer's \\ name"),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"],
                                     enforcement="auto"),
        physical={"bigquery": {
            "partition_by": {"field": "signup_date", "granularity": "day"},
            "cluster_by": ["customer_id"],
        }},
        grants=_grants(mt),
        description="Customers",
    )
    orders_columns = [
        _column(mt, "order_id", "bigint", nullable=False, description="Order key"),
        _column(mt, "customer_id", "bigint", nullable=False, description="FK to customer"),
        _column(mt, "c_string", "string", default="'n/a'", description="plain string"),
        _column(mt, "c_string_n", "string(20)", description="Line one\nline two"),
        _column(mt, "c_char", "char(3)"),
        _column(mt, "c_smallint", "smallint"),
        _column(mt, "c_integer", "integer", default="0"),
        _column(mt, "c_bigint", "bigint"),
        _column(mt, "c_numeric", "decimal(10,2)", description="small decimal"),
        _column(mt, "c_bignumeric", "decimal(40,10)"),
        _column(mt, "c_float32", "float32"),
        _column(mt, "c_float64", "float64"),
        _column(mt, "c_boolean", "boolean", default="true"),
        _column(mt, "c_date", "date", default="current_date"),
        _column(mt, "c_time", "time"),
        _column(mt, "c_timestamp", "timestamp"),
        _column(mt, "created_at", "timestamp_tz", nullable=False,
                default="current_timestamp", description="Creation time"),
        _column(mt, "c_binary", "binary"),
        _column(mt, "c_binary_n", "binary(16)"),
        _column(mt, "c_json", "json"),
        _column(mt, "c_uuid", "uuid"),
        _column(mt, "c_array", "array<bigint>"),
        _column(mt, "c_struct", "struct<a:bigint,b:string>"),
        _column(mt, "c_geography", "geography"),
    ]
    orders = _node(
        mt,
        "orders",
        orders_columns,
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"],
                                     enforcement="auto"),
        foreign_keys=[mt.ForeignKey(
            name="fk_orders_customer",
            columns=["customer_id"],
            ref_unique_id="entity.shop.customer",
            referenced_columns=["customer_id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement="auto",
        )],
        physical={"bigquery": {
            "partition_by": {"field": "created_at", "granularity": "month"},
            "cluster_by": ["customer_id", "c_string", "c_date", "c_bigint"],
            "require_partition_filter": True,
            "partition_expiration_days": 30,
            "labels": {"team": "data", "env": "dev"},
        }},
        grants=_grants(mt),
        description="Orders, with \"quotes\" and it's apostrophe",
    )
    events = _node(
        mt,
        "events",
        [
            _column(mt, "event_id", "bigint", nullable=False),
            _column(mt, "event_ts", "timestamp", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_events", columns=["event_id"],
                                     enforcement="auto"),
        physical={"bigquery": {
            "partition_by": {"field": "event_ts", "granularity": "hour"},
            "require_partition_filter": False,
        }},
    )
    daily = _node(
        mt,
        "daily",
        [
            _column(mt, "day", "date", nullable=False),
            _column(mt, "value", "float64"),
        ],
        physical={"bigquery": {
            "partition_by": {"field": "day", "granularity": "year"},
        }},
    )
    ranged = _node(
        mt,
        "ranged",
        [
            _column(mt, "bucket_id", "integer", nullable=False),
            _column(mt, "payload", "string"),
        ],
        physical={"bigquery": {
            "partition_by": {"field": "bucket_id",
                             "range": {"start": 0, "end": 1000, "interval": 10}},
            "cluster_by": ["payload"],
        }},
    )
    nodes = [customer, orders, events, daily, ranged]
    manifest = mt.Manifest(
        metadata={"dmt_schema_version": 1, "dmt_version": "0.1.0",
                  "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"},
        project_name="shop",
        target_name="dev",
        adapter_type="bigquery",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )
    return manifest, nodes


def _modes(node):
    modes = {}
    pk = node.primary_key
    if pk is not None:
        modes[pk.name] = "informational"
    for fk in node.foreign_keys:
        modes[fk.name] = "informational"
    return modes


def _collect(d, mt, manifest, nodes):
    caps = field(d, "capabilities")

    def cap(name):
        return field(caps, name)

    statements = []

    def add(label, result):
        assert isinstance(result, list), label
        for sql in result:
            statements.append((label, sql))

    add("create_schema", d.create_schema("core"))
    add("create_schema(db)", d.create_schema("core", "proj"))

    for n in nodes:
        modes = _modes(n)
        add("create_table " + n.name, d.create_table(n, modes))
        add("create_table nofk " + n.name, d.create_table(n, modes, foreign_keys=False))
        add("drop_table " + n.name, d.drop_table(n))
        if cap("rename_table"):
            add("rename_table " + n.name, d.rename_table(n, n.name + "_renamed"))

        new_col = _column(mt, "added_col", "string(50)", description="added later")
        add("add_column " + n.name, d.add_column(n, new_col))
        add("add_column geo " + n.name,
            d.add_column(n, _column(mt, "added_geo", "geography")))
        add("drop_column " + n.name, d.drop_column(n, n.columns[-1].name))
        if cap("rename_column"):
            add("rename_column " + n.name,
                d.rename_column(n, n.columns[-1].name, "renamed_col"))

        for c in n.columns:
            if cap("alter_type"):
                add("alter_column_type " + n.name + "." + c.name,
                    d.alter_column_type(n, c, old=c))
            nullable_c = _column(mt, c.name, c.type, nullable=True)
            add("alter_column_nullable " + n.name + "." + c.name,
                d.alter_column_nullable(n, nullable_c))
            add("alter_column_default " + n.name + "." + c.name,
                d.alter_column_default(n, c))
            add("alter_column_default drop " + n.name + "." + c.name,
                d.alter_column_default(n, _column(mt, c.name, c.type, default=None)))
            if cap("comments"):
                add("comment_column " + n.name + "." + c.name, d.comment_column(n, c))
                add("comment_column described " + n.name + "." + c.name,
                    d.comment_column(n, _column(mt, c.name, c.type,
                                                description="It's \\ described")))

        if cap("comments"):
            add("comment_table " + n.name, d.comment_table(n))

        alter_add = cap("alter_add")
        pk = n.primary_key
        if pk is not None and alter_add["primary_key"]:
            add("add_constraint pk " + n.name,
                d.add_constraint(n, "primary_key", pk, "informational"))
        for fk in n.foreign_keys:
            if alter_add["foreign_key"]:
                add("add_constraint fk " + n.name,
                    d.add_constraint(n, "foreign_key", fk, "informational"))
        if cap("drop_constraint"):
            if pk is not None:
                add("drop_constraint pk " + n.name,
                    d.drop_constraint(n, "primary_key", pk.name))
            for fk in n.foreign_keys:
                add("drop_constraint fk " + n.name,
                    d.drop_constraint(n, "foreign_key", fk.name))

        if cap("grants"):
            for g in n.grants:
                add("grant " + n.name + " " + g.privilege, d.grant(n, g))
                add("revoke " + n.name + " " + g.privilege, d.revoke(n, g))

        new_node = _node(
            mt, n.name,
            list(n.columns) + [_column(mt, "extra_col", "string")],
            primary_key=n.primary_key,
            foreign_keys=n.foreign_keys,
            physical=n.physical,
            grants=n.grants,
            description=n.description,
        )
        add("rebuild_table " + n.name, d.rebuild_table(n, new_node, _modes(new_node)))

    return statements


@pytest.mark.parametrize("quoting", [False, True])
def test_every_ddl_statement_parses_as_bigquery(quoting):
    mt = _mt()
    manifest, nodes = _build(mt)
    d = dialect_bigquery.dialect(quoting=quoting)
    bound = d.bind(manifest)
    assert bound is d

    statements = _collect(d, mt, manifest, nodes)
    assert statements, "no DDL statements were rendered"

    failures = []
    for label, sql in statements:
        assert isinstance(sql, str) and sql.strip(), label
        try:
            sqlglot.parse_one(sql, read="bigquery")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))
    assert not failures, "\n".join(failures)