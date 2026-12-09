# hotdocs-criterion: sha256:bc97c17623a1561919b89156f8a348337189c676ab18f8a0ae4f0aaa2876b619
"""AC-BQ-008 (R-BQ-007): every DDL statement the BigQuery dialect renders
parses with sqlglot read="bigquery" without raising."""

import copy
import importlib.util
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), module_name)


TRICKY = "It's a \"quoted\" back\\slash\nsecond line\rend"


def _column(name, type_text, *, nullable=True, default=None, description=""):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _all_columns():
    return [
        _column("order_id", "bigint", nullable=False, description="Order id"),
        _column("customer_id", "bigint", nullable=False, description=TRICKY),
        _column("col_string", "string", default="'n/a'", description="plain"),
        _column("col_string_n", "string(20)", description=TRICKY),
        _column("col_char", "char(3)"),
        _column("col_smallint", "smallint", default="0"),
        _column("col_integer", "integer"),
        _column("col_bigint", "bigint"),
        _column("col_decimal", "decimal(10,2)"),
        _column("col_bigdecimal", "decimal(40,10)"),
        _column("col_float32", "float32"),
        _column("col_float64", "float64"),
        _column("col_boolean", "boolean", default="true"),
        _column("col_date", "date", default="current_date"),
        _column("col_time", "time"),
        _column("col_ts", "timestamp"),
        _column("col_ts_tz", "timestamp_tz", default="current_timestamp",
                description="created at"),
        _column("col_binary", "binary"),
        _column("col_binary_n", "binary(16)"),
        _column("col_json", "json"),
        _column("col_uuid", "uuid"),
        _column("col_array", "array<string>"),
        _column("col_struct", "struct<a:bigint,b:string>"),
        _column("col_geography", "geography"),
    ]


def _node(unique_id, name, columns, **extra):
    d = {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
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
    d.update(extra)
    return d


PARTITIONS = {
    "ts_tz_hour": {"field": "col_ts_tz", "granularity": "hour"},
    "ts_tz_default": {"field": "col_ts_tz"},
    "datetime_day": {"field": "col_ts", "granularity": "day"},
    "date_day": {"field": "col_date", "granularity": "day"},
    "date_month": {"field": "col_date", "granularity": "month"},
    "date_year": {"field": "col_date", "granularity": "year"},
    "range": {"field": "col_bigint", "range": {"start": 0, "end": 1000, "interval": 10}},
}


def _orders_dict(partition):
    return _node(
        "entity.shop.orders",
        "orders",
        _all_columns(),
        description=TRICKY,
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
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
        grants=[
            {"privilege": "select", "to": ["group:analysts@example.com", "user:o'brien@example.com"]},
            {"privilege": "insert", "to": ["serviceAccount:etl@example.iam.gserviceaccount.com"]},
            {"privilege": "update", "to": ["group:writers@example.com"]},
            {"privilege": "delete", "to": ["group:writers@example.com"]},
            {"privilege": "all", "to": ["user:admin@example.com"]},
        ],
        physical={"bigquery": {
            "partition_by": partition,
            "cluster_by": ["customer_id", "col_string", "col_date", "col_bigint"],
            "require_partition_filter": True,
            "partition_expiration_days": 30,
            "labels": {"team": "data", "quote\"key": "it's \"v\""},
        }},
    )


def _customer_dict():
    return _node(
        "entity.shop.customer",
        "customer",
        [_column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )


def _manifest(mt, nodes):
    return mt.manifest_from_dict({
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "bigquery",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {field(n, "unique_id") if not isinstance(n, dict) else n["unique_id"]: n
                  for n in nodes},
    })


def _cap(caps, name, kind=None):
    value = field(caps, name)
    if kind is not None:
        value = field(value, kind)
    return value


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("partition_key", sorted(PARTITIONS))
def test_every_rendered_ddl_statement_parses_as_bigquery(quoting, partition_key):
    mt = _load_dep("manifest-types")

    orders_d = _orders_dict(PARTITIONS[partition_key])
    customer_d = _customer_dict()
    manifest = _manifest(mt, [orders_d, customer_d])
    node = field(manifest, "nodes")["entity.shop.orders"]

    # A second version of the node for rebuild_table (one column dropped,
    # one type changed).
    new_d = copy.deepcopy(orders_d)
    new_d["columns"] = [c for c in new_d["columns"] if c["name"] != "col_char"]
    for c in new_d["columns"]:
        if c["name"] == "col_decimal":
            c["type"] = "decimal(12,2)"
    new_node = field(_manifest(mt, [new_d, customer_d]), "nodes")["entity.shop.orders"]

    d = dialect_bigquery.dialect(quoting=quoting)
    assert d.bind(manifest) is d
    caps = d.capabilities

    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}

    columns = {field(c, "name"): c for c in field(node, "columns")}
    statements = []

    def add(label, result):
        assert isinstance(result, list), label + " did not return a list"
        for sql in result:
            statements.append((label, sql))

    add("create_schema", d.create_schema("core"))
    add("create_schema(db)", d.create_schema("core", "my-project"))
    add("create_table", d.create_table(node, modes))
    add("create_table(no fk)", d.create_table(node, modes, foreign_keys=False, indexes=False))
    add("drop_table", d.drop_table(node))
    if _cap(caps, "rename_table"):
        add("rename_table", d.rename_table(node, "orders_v2"))

    new_col = mt.Column(name="col_added", type="string(50)", nullable=True,
                        default="'x'", description=TRICKY)
    add("add_column", d.add_column(node, new_col))
    add("drop_column", d.drop_column(node, "col_char"))
    if _cap(caps, "rename_column"):
        add("rename_column", d.rename_column(node, "col_string", "col_text"))

    if _cap(caps, "alter_type"):
        old_dec = columns["col_decimal"]
        wider = copy.deepcopy(old_dec)
        wider.type = "decimal(12,2)"
        add("alter_column_type", d.alter_column_type(node, wider, old=old_dec))
        old_s = columns["col_string_n"]
        widened = copy.deepcopy(old_s)
        widened.type = "string"
        add("alter_column_type(string)", d.alter_column_type(node, widened, old=old_s))

    relaxed = copy.deepcopy(columns["customer_id"])
    relaxed.nullable = True
    add("alter_column_nullable", d.alter_column_nullable(node, relaxed))

    add("alter_column_default(set)", d.alter_column_default(node, columns["col_string"]))
    add("alter_column_default(set ts)", d.alter_column_default(node, columns["col_ts_tz"]))
    add("alter_column_default(drop)", d.alter_column_default(node, columns["col_integer"]))

    pk = field(node, "primary_key")
    fk = field(node, "foreign_keys")[0]
    if _cap(caps, "alter_add", "primary_key"):
        add("add_constraint(pk)", d.add_constraint(node, "primary_key", pk, "informational"))
    if _cap(caps, "alter_add", "foreign_key"):
        add("add_constraint(fk)", d.add_constraint(node, "foreign_key", fk, "informational"))
    if _cap(caps, "drop_constraint"):
        add("drop_constraint(pk)", d.drop_constraint(node, "primary_key", "pk_orders"))
        add("drop_constraint(fk)", d.drop_constraint(node, "foreign_key", "fk_orders_customer"))

    if _cap(caps, "comments"):
        add("comment_table", d.comment_table(node))
        for c in field(node, "columns"):
            add("comment_column(" + field(c, "name") + ")", d.comment_column(node, c))

    if _cap(caps, "grants"):
        for g in field(node, "grants"):
            add("grant(" + field(g, "privilege") + ")", d.grant(node, g))
            add("revoke(" + field(g, "privilege") + ")", d.revoke(node, g))

    if _cap(caps, "indexes"):
        idx = mt.Index(name="ix_orders_customer", columns=["customer_id"], unique=False)
        add("create_index", d.create_index(node, idx))
        add("drop_index", d.drop_index(node, "ix_orders_customer"))

    add("rebuild_table", d.rebuild_table(node, new_node, modes))

    assert statements, "no statements rendered"

    failures = []
    for label, sql in statements:
        try:
            sqlglot.parse_one(sql, read="bigquery")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + type(exc).__name__ + ": " + str(exc))

    assert not failures, "statements failing to parse as BigQuery:\n" + "\n".join(failures)