# hotdocs-criterion: sha256:65e7b34e5ffeddfdabefbaf6b630afba4f08ba382a8da350e361bde84e65d771
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_tsql


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def opt_field(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    out = []
    for start in (Path(dialect_tsql.__file__).resolve(), Path(__file__).resolve(),
                  Path(os.getcwd()).resolve() / "x"):
        for p in start.parents:
            if p.name == "gen":
                out.append(p)
            if (p / "gen").is_dir():
                out.append(p / "gen")
    return out


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    raise AssertionError("dependency not found: " + slug)


_MT = {}


def manifest_types():
    if "m" not in _MT:
        _MT["m"] = _load_dep("manifest-types")
    return _MT["m"]


COMMON_TYPES = [
    "string", "string(100)", "char(10)", "smallint", "integer", "bigint",
    "decimal(18,2)", "float32", "float64", "boolean", "date", "time",
    "timestamp", "binary", "binary(16)", "json", "uuid",
]

VARIANT_TYPES = {
    "sqlserver": COMMON_TYPES + ["string(5000)", "timestamp_tz", "geography"],
    "synapse": COMMON_TYPES + ["string(4000)", "timestamp_tz"],
    "fabric": COMMON_TYPES + ["string(8000)"],
}

PHYSICAL = {
    "sqlserver": {"data_compression": "page"},
    "synapse": {"distribution": "hash", "distribution_column": "order_id",
                "index": "clustered_columnstore"},
    "fabric": {},
}

DEFAULTS = {
    "integer": "0",
    "boolean": "true",
    "date": "current_date",
    "timestamp": "current_timestamp",
    "string(100)": "'n/a'",
}

METADATA = {"dmt_schema_version": 1, "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"}


def col_name(type_text):
    out = []
    for ch in type_text:
        out.append(ch if ch.isalnum() else "_")
    return ("c_" + "".join(out)).rstrip("_")


def column(name, type_text, *, nullable=True, default=None, identity=False,
           description=""):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": default,
        "identity": identity, "description": description, "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def node_dict(unique_id, name, columns, *, primary_key=None, unique_keys=None,
              foreign_keys=None, checks=None, indexes=None, physical=None,
              grants=None, description=""):
    return {
        "unique_id": unique_id, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": description, "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
        "checks": checks or [], "indexes": indexes or [],
        "physical": physical or {}, "grants": grants or [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def manifest_dict(variant, nodes):
    return {
        "metadata": dict(METADATA),
        "project_name": "shop", "target_name": "dev", "adapter_type": variant,
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def build(variant, caps):
    mt = manifest_types()
    identity_ok = bool(opt_field(caps, "identity", False))
    cols = [column("order_id", "bigint", nullable=False, identity=identity_ok,
                   description="Order id")]
    cols.append(column("customer_id", "bigint", nullable=False,
                       description="Customer"))
    for t in VARIANT_TYPES[variant]:
        cols.append(column(col_name(t), t, nullable=True, default=DEFAULTS.get(t),
                           description="Column of type " + t))
    indexes = []
    if opt_field(caps, "indexes", False):
        indexes = [{"name": "ix_orders_customer_id", "columns": ["customer_id"],
                    "unique": False}]
    orders = node_dict(
        "entity.shop.orders", "orders", cols,
        primary_key={"name": "pk_orders", "columns": ["order_id"],
                     "enforcement": "auto"},
        unique_keys=[{"name": "uq_orders_customer", "columns": ["customer_id", "order_id"],
                      "enforcement": "auto"}],
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_1", "expression": "c_integer >= 0",
                 "enforcement": "auto"}],
        indexes=indexes,
        physical={variant: dict(PHYSICAL[variant]),
                  "snowflake": {"cluster_by": ["order_id"]}},
        grants=[{"privilege": "select", "to": ["analyst"]},
                {"privilege": "all", "to": ["etl_role"]}],
        description="All orders",
    )
    customer = node_dict(
        "entity.shop.customer", "customer",
        [column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"],
                     "enforcement": "auto"},
    )
    new_orders = dict(orders)
    new_orders["columns"] = list(cols) + [column("extra_note", "string(100)")]
    m = mt.manifest_from_dict(manifest_dict(variant, {
        "entity.shop.orders": orders, "entity.shop.customer": customer}))
    m2 = mt.manifest_from_dict(manifest_dict(variant, {
        "entity.shop.orders": new_orders, "entity.shop.customer": customer}))
    return m, field(m, "nodes")["entity.shop.orders"], field(m2, "nodes")["entity.shop.orders"]


def make_column(variant, name, type_text, default=None):
    mt = manifest_types()
    m = mt.manifest_from_dict(manifest_dict(variant, {
        "entity.shop.tmp": node_dict("entity.shop.tmp", "tmp",
                                     [column(name, type_text, default=default)])}))
    return field(field(m, "nodes")["entity.shop.tmp"], "columns")[0]


def find_column(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column not found: " + name)


def constraints_of(node):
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


def resolve_modes(node, caps):
    defaults = field(caps, "defaults")
    modes = {}
    for kind, k in constraints_of(node):
        enf = field(k, "enforcement")
        modes[field(k, "name")] = defaults[kind] if enf == "auto" else enf
    return modes


def render_all(d, variant):
    caps = field(d, "capabilities")
    manifest, node, new_node = build(variant, caps)
    d.bind(manifest)
    modes = resolve_modes(node, caps)

    out = []
    out += d.create_schema("core")
    out += d.create_table(node, modes)
    out += d.drop_table(node)
    if opt_field(caps, "rename_table", True):
        out += d.rename_table(node, "orders_v2")
    out += d.add_column(node, make_column(variant, "note", "string(100)", default="'x'"))
    out += d.drop_column(node, "c_bigint")
    if opt_field(caps, "rename_column", False):
        out += d.rename_column(node, "c_integer", "c_integer2")
    int_col = find_column(node, "c_integer")
    if opt_field(caps, "alter_type", False):
        out += d.alter_column_type(node, find_column(new_node, "c_integer"), old=int_col)
        out += d.alter_column_nullable(node, find_column(node, "customer_id"))
        out += d.alter_column_nullable(node, int_col)
    out += d.alter_column_default(node, int_col)

    alter_add = field(caps, "alter_add")
    for kind, k in constraints_of(node):
        name = field(k, "name")
        mode = modes[name]
        if mode in ("native", "informational") and alter_add.get(kind):
            out += d.add_constraint(node, kind, k, mode)
            if opt_field(caps, "drop_constraint", True):
                out += d.drop_constraint(node, kind, name)

    if opt_field(caps, "indexes", False):
        for i in field(node, "indexes"):
            out += d.create_index(node, i)
            out += d.drop_index(node, field(i, "name"))
    if opt_field(caps, "comments", False):
        out += d.comment_table(node)
        for c in field(node, "columns"):
            out += d.comment_column(node, c)
    if opt_field(caps, "grants", True):
        for g in field(node, "grants"):
            out += d.grant(node, g)
            out += d.revoke(node, g)
    out += d.rebuild_table(node, new_node, modes)
    return out


def exempt(variant, sql):
    return (variant in ("synapse", "fabric")
            and sql.lstrip().upper().startswith("CREATE TABLE")
            and "NOT ENFORCED" in sql.upper())


@pytest.mark.parametrize("quoting", [False, True])
@pytest.mark.parametrize("variant", ["sqlserver", "synapse", "fabric"])
def test_every_rendered_statement_parses_as_tsql(variant, quoting):
    import sqlglot

    d = dialect_tsql.dialect(variant, quoting=quoting)
    statements = render_all(d, variant)
    assert statements, "no statements rendered"
    failures = []
    checked = 0
    for sql in statements:
        assert isinstance(sql, str)
        if exempt(variant, sql):
            continue
        checked += 1
        try:
            sqlglot.parse_one(sql, read="tsql")
        except Exception as exc:  # noqa: BLE001
            failures.append(sql + "\n  -> " + type(exc).__name__ + ": " + str(exc))
    assert checked > 0
    assert not failures, "statements failed to parse:\n" + "\n\n".join(failures)