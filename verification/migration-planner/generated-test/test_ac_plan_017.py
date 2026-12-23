# hotdocs-criterion: sha256:cf5643037cf4983d8c29bff64831ab7a7a3e6a880b2aee51d0b3e2ca0d5dab2f
import importlib.util
import re
import sys
from pathlib import Path

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _column(name):
    return {
        "name": name, "type": "bigint", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _metadata():
    return {"dmt_schema_version": 1, "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"}


def _manifest(manifest_types):
    node = {
        "unique_id": "entity.shop.orders", "resource_type": "entity", "package": "shop",
        "name": "orders", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("id"), _column("amount"), _column("customer_id")],
        "primary_key": None, "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": [
            {"name": "ix_amt", "columns": ["amount", "customer_id"], "unique": False},
            {"name": "ix_cust", "columns": ["customer_id"], "unique": False},
        ],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
    d = {
        "metadata": _metadata(), "project_name": "shop", "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": node},
    }
    return manifest_types.manifest_from_dict(d)


def _catalog(dialect):
    cols = []
    for pos, name in enumerate(["id", "amount", "customer_id"], start=1):
        cols.append({
            "table_schema": "core", "table_name": "orders", "column_name": name,
            "ordinal_position": pos, "data_type": "BIGINT", "is_nullable": "YES",
            "column_default": None, "comment": None, "is_identity": "NO",
        })
    rows = {
        "tables": [{"table_schema": "core", "table_name": "orders", "comment": None}],
        "columns": cols,
        "key_constraints": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [
            {"table_schema": "core", "table_name": "orders", "index_name": "ix_amt",
             "is_unique": False, "column_name": "amount", "ordinal_position": 1},
            {"table_schema": "core", "table_name": "orders", "index_name": "ix_gone",
             "is_unique": False, "column_name": "customer_id", "ordinal_position": 1},
        ],
    }
    return dialect.build_catalog(rows)


def _sql_text(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        sql = "\n".join(sql)
    return sql or ""


def _strip_quotes(name):
    return name.strip().strip('"').strip("`").strip("[]")


def _index_name(step):
    sql = _sql_text(step)
    m = re.search(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(\S+)\s+ON", sql, re.IGNORECASE)
    if m:
        return _strip_quotes(m.group(1).split(".")[-1])
    m = re.search(r"DROP\s+INDEX\s+(?:IF\s+EXISTS\s+)?(\S+)", sql, re.IGNORECASE)
    if m:
        return _strip_quotes(m.group(1).split(".")[-1])
    return None


def _index_columns(step):
    sql = _sql_text(step)
    m = re.search(r"ON\s+\S+\s*\(([^)]*)\)", sql, re.IGNORECASE)
    assert m, "no column list in " + repr(sql)
    return [_strip_quotes(c) for c in m.group(1).split(",")]


def test_ac_plan_017_replaced_index_dropped_before_recreated():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    dialect = dialect_core.BaseDialect()
    catalog = _catalog(dialect_core.BaseDialect())
    manifest = _manifest(manifest_types)

    p = migration_planner.plan(manifest, catalog, dialect)
    steps = list(field(p, "steps"))

    orders = [
        s for s in steps
        if field(s, "unique_id") in ("entity.shop.orders", "table.core.orders")
        or field(s, "relation_key") == "core.orders"
    ]

    observed = [(field(s, "kind"), _index_name(s), field(s, "phase")) for s in orders]
    expected = [
        ("drop_index", "ix_amt", "drop_constraint"),
        ("add_index", "ix_amt", "index"),
        ("add_index", "ix_cust", "index"),
        ("drop_index", "ix_gone", "drop"),
    ]
    assert observed == expected, observed

    # ix_amt is re-created on the new column list
    assert _index_columns(orders[1]) == ["amount", "customer_id"]
    assert _index_columns(orders[2]) == ["customer_id"]

    # ix_amt dropped exactly once and created exactly once, drop first (whole plan)
    amt_drops = [i for i, s in enumerate(steps)
                 if field(s, "kind") == "drop_index" and _index_name(s) == "ix_amt"]
    amt_creates = [i for i, s in enumerate(steps)
                   if field(s, "kind") == "add_index" and _index_name(s) == "ix_amt"]
    assert len(amt_drops) == 1, amt_drops
    assert len(amt_creates) == 1, amt_creates
    assert amt_drops[0] < amt_creates[0]