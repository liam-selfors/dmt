# hotdocs-criterion: sha256:35d5c8d6ba1aa5da0fcd55cff7eb570acb2216ca1750ab9421975e0a78bfad13
"""AC-RS-006: every DDL statement the Redshift dialect renders parses with
sqlglot read="redshift" without raising."""

import copy
import importlib.util
import os
import sys
from pathlib import Path

import pytest
import sqlglot

import dialect_redshift


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def set_field(value, name, new):
    if isinstance(value, dict):
        value[name] = new
    else:
        setattr(value, name, new)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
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
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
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


def _node(unique_id, name, columns, *, primary_key=None, unique_keys=None,
          foreign_keys=None, checks=None, physical=None, grants=None,
          description=""):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": physical or {},
        "grants": grants or [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict(manifest_types, nodes):
    return {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "redshift",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _pick_type(d, candidates):
    for text in candidates:
        try:
            d.render_type(text)
        except Exception:
            continue
        return text
    raise AssertionError("no candidate logical type text rendered: " + repr(candidates))


def _orders_columns(d, extra=False):
    array_type = _pick_type(
        d, ["array<integer>", "array<int>", "array(integer)", "array[integer]", "array"]
    )
    struct_type = _pick_type(
        d,
        ["struct<a integer>", "struct<a: integer>", "struct<a:integer>",
         "struct(a integer)", "struct"],
    )
    cols = [
        _column("id", "bigint", nullable=False, identity=True,
                description="Surrogate key"),
        _column("customer_id", "bigint", nullable=False,
                description="The customer's id"),
        _column("c_string", "string", default="'new'"),
        _column("c_string_n", "string(100)"),
        _column("c_char", "char(10)"),
        _column("c_smallint", "smallint", default="0"),
        _column("c_integer", "integer"),
        _column("c_decimal", "decimal(18,2)", default="0"),
        _column("c_float32", "float32"),
        _column("c_float64", "float64"),
        _column("c_boolean", "boolean", default="true", nullable=False),
        _column("c_date", "date", default="current_date"),
        _column("c_time", "time"),
        _column("created_at", "timestamp", default="current_timestamp",
                nullable=False),
        _column("c_timestamp_tz", "timestamp_tz"),
        _column("c_binary", "binary"),
        _column("c_binary_n", "binary(16)"),
        _column("c_json", "json"),
        _column("c_uuid", "uuid"),
        _column("c_array", array_type),
        _column("c_struct", struct_type),
        _column("c_geography", "geography"),
    ]
    if extra:
        cols.append(_column("c_added", "integer", description="Added later"))
    return cols


def _orders_node(d, physical, extra=False):
    return _node(
        "entity.shop.orders",
        "orders",
        _orders_columns(d, extra=extra),
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[
            {"name": "uq_orders_uuid", "columns": ["c_uuid", "c_date"],
             "enforcement": "auto"}
        ],
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["customer_id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        checks=[{"name": "ck_orders_1", "expression": "c_decimal >= 0",
                 "enforcement": "auto"}],
        physical=physical,
        grants=[
            {"privilege": "select", "to": ["analyst", "reporter"]},
            {"privilege": "insert", "to": ["loader"]},
            {"privilege": "all", "to": ["admin_role"]},
        ],
        description="One row per order; it's the fact table",
    )


def _customer_node():
    return _node(
        "entity.shop.customer",
        "customer",
        [
            _column("customer_id", "bigint", nullable=False),
            _column("customer_name", "string(200)", description="Name"),
        ],
        primary_key={"name": "pk_customer", "columns": ["customer_id"],
                     "enforcement": "auto"},
        description="Customers",
    )


PHYSICAL_VARIANTS = [
    {"redshift": {"diststyle": "key", "distkey": "customer_id",
                  "sortkey": ["created_at", "id"], "sortkey_style": "interleaved",
                  "backup": False}},
    {"redshift": {"diststyle": "even", "sortkey": ["created_at"],
                  "sortkey_style": "compound", "backup": True}},
    {"redshift": {"diststyle": "all", "sortkey": ["id"]}},
    {"redshift": {"diststyle": "auto", "backup": False}},
    {"redshift": {"distkey": "id", "sortkey": ["id", "created_at"]}},
]


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("physical_index", range(len(PHYSICAL_VARIANTS)))
def test_ac_rs_006_every_rendered_ddl_parses_as_redshift(quoting, physical_index):
    manifest_types = _load_dependency("manifest-types")
    d = dialect_redshift.dialect(quoting=quoting)

    physical = copy.deepcopy(PHYSICAL_VARIANTS[physical_index])
    orders_dict = _orders_node(d, physical)
    customer_dict = _customer_node()
    manifest = manifest_types.manifest_from_dict(
        _manifest_dict(manifest_types, [copy.deepcopy(customer_dict),
                                        copy.deepcopy(orders_dict)])
    )
    d.bind(manifest)

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    customer = nodes["entity.shop.customer"]

    new_manifest = manifest_types.manifest_from_dict(
        _manifest_dict(manifest_types, [copy.deepcopy(customer_dict),
                                        _orders_node(d, copy.deepcopy(physical),
                                                     extra=True)])
    )
    orders_new = field(new_manifest, "nodes")["entity.shop.orders"]

    modes = {
        "pk_orders": "informational",
        "uq_orders_uuid": "informational",
        "fk_orders_customer": "informational",
        "ck_orders_1": "test",
    }
    customer_modes = {"pk_customer": "informational"}

    statements = []

    def collect(label, result):
        assert isinstance(result, list), label + " did not return a list"
        for sql in result:
            statements.append((label, sql))

    collect("create_schema", d.create_schema("core"))
    collect("create_schema(database)", d.create_schema("core", database="dev"))
    collect("create_table(customer)", d.create_table(customer, customer_modes))
    collect("create_table(orders)", d.create_table(orders, modes))
    collect("create_table(orders, no fks)",
            d.create_table(orders, modes, foreign_keys=False, indexes=False))
    collect("drop_table", d.drop_table(orders))
    collect("rename_table", d.rename_table(orders, "orders_renamed"))

    for column in field(orders, "columns"):
        collect("add_column(" + field(column, "name") + ")", d.add_column(orders, column))
        collect("comment_column(" + field(column, "name") + ")",
                d.comment_column(orders, column))
    collect("drop_column", d.drop_column(orders, "c_string_n"))
    collect("rename_column", d.rename_column(orders, "c_string_n", "c_string_m"))

    old_col = next(c for c in field(orders, "columns")
                   if field(c, "name") == "c_string_n")
    new_col = copy.deepcopy(old_col)
    set_field(new_col, "type", "string(200)")
    collect("alter_column_type", d.alter_column_type(orders, new_col, old=old_col))

    pk = field(orders, "primary_key")
    uq = field(orders, "unique_keys")[0]
    fk = field(orders, "foreign_keys")[0]
    collect("add_constraint(pk)",
            d.add_constraint(orders, "primary_key", pk, "informational"))
    collect("add_constraint(unique)",
            d.add_constraint(orders, "unique", uq, "informational"))
    collect("add_constraint(fk)",
            d.add_constraint(orders, "foreign_key", fk, "informational"))
    collect("drop_constraint(pk)",
            d.drop_constraint(orders, "primary_key", field(pk, "name")))
    collect("drop_constraint(unique)",
            d.drop_constraint(orders, "unique", field(uq, "name")))
    collect("drop_constraint(fk)",
            d.drop_constraint(orders, "foreign_key", field(fk, "name")))

    collect("comment_table", d.comment_table(orders))
    for g in field(orders, "grants"):
        collect("grant(" + field(g, "privilege") + ")", d.grant(orders, g))
        collect("revoke(" + field(g, "privilege") + ")", d.revoke(orders, g))

    collect("rebuild_table", d.rebuild_table(orders, orders_new, modes))

    assert statements, "no statements were rendered"
    assert any(sql.startswith("CREATE TABLE") for _, sql in statements)

    failures = []
    for label, sql in statements:
        try:
            sqlglot.parse_one(sql, read="redshift")
        except Exception as exc:  # noqa: BLE001
            failures.append(label + ": " + repr(sql) + " -> " + repr(exc))

    assert not failures, "statements failed to parse:\n" + "\n".join(failures)