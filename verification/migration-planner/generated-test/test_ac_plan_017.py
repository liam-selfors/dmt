# hotdocs-criterion: sha256:defe5c387c6d48f49e8405cd893f79fc3fedefc9d31a2a8a267b6f80250a076b
"""AC-PLAN-017: a replaced index is dropped in the drop_constraint phase and
re-created in the index phase; an index no longer declared is dropped in the
drop phase (R-PLAN-003)."""

import importlib.util
import os
import re
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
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


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.0.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "test",
}


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, indexes, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "orders",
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
        "indexes": indexes,
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest_dict(project_name, nodes):
    return {
        "metadata": dict(METADATA),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def _build():
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    desired = _node(
        "entity.shop.orders",
        "entity",
        "shop",
        [
            _column("id", "bigint"),
            _column("amount", "decimal(10,2)"),
            _column("customer_id", "bigint"),
        ],
        [
            {"name": "ix_amt", "columns": ["amount", "customer_id"], "unique": False},
            {"name": "ix_cust", "columns": ["customer_id"], "unique": False},
        ],
        "models/orders.yml",
    )
    actual = _node(
        "table.core.orders",
        "table",
        None,
        [
            _column("id", "bigint", "BIGINT"),
            _column("amount", "decimal(10,2)", "DECIMAL(10,2)"),
            _column("customer_id", "bigint", "BIGINT"),
        ],
        [
            {"name": "ix_amt", "columns": ["amount"], "unique": False},
            {"name": "ix_gone", "columns": ["customer_id"], "unique": False},
        ],
        None,
    )
    manifest = manifest_types.manifest_from_dict(
        _manifest_dict("shop", {"entity.shop.orders": desired})
    )
    catalog = manifest_types.manifest_from_dict(
        _manifest_dict(None, {"table.core.orders": actual})
    )
    dialect = dialect_core.BaseDialect()
    return manifest, catalog, dialect


_DROP_RE = re.compile(r"^\s*DROP\s+INDEX\s+(\S+)\s*$", re.IGNORECASE)
_CREATE_RE = re.compile(
    r"^\s*CREATE\s+(?:UNIQUE\s+)?INDEX\s+(\S+)\s+ON\s+\S+\s*\((.*)\)\s*$",
    re.IGNORECASE | re.DOTALL,
)


def _strip_quotes(name):
    return name.strip().strip('"')


def _describe(step):
    kind = field(step, "kind")
    sql = field(step, "sql")
    if kind == "drop_index":
        m = _DROP_RE.match(sql)
        assert m, "unexpected drop_index SQL: " + repr(sql)
        name = _strip_quotes(m.group(1).split(".")[-1])
        return (field(step, "phase"), kind, name, None)
    if kind == "add_index":
        m = _CREATE_RE.match(sql)
        assert m, "unexpected add_index SQL: " + repr(sql)
        name = _strip_quotes(m.group(1).split(".")[-1])
        cols = [_strip_quotes(c) for c in m.group(2).split(",")]
        return (field(step, "phase"), kind, name, cols)
    return (field(step, "phase"), kind, None, None)


def test_ac_plan_017_replaced_index_dropped_before_recreated():
    manifest, catalog, dialect = _build()

    p = migration_planner.plan(manifest, catalog, dialect)

    steps = [s for s in field(p, "steps") if field(s, "relation_key") == "core.orders"]
    described = [_describe(s) for s in steps]

    assert described == [
        ("drop_constraint", "drop_index", "ix_amt", None),
        ("index", "add_index", "ix_amt", ["amount", "customer_id"]),
        ("index", "add_index", "ix_cust", ["customer_id"]),
        ("drop", "drop_index", "ix_gone", None),
    ], described

    drops = [i for i, d in enumerate(described) if d[1] == "drop_index" and d[2] == "ix_amt"]
    creates = [i for i, d in enumerate(described) if d[1] == "add_index" and d[2] == "ix_amt"]
    assert len(drops) == 1
    assert len(creates) == 1
    assert drops[0] < creates[0]

    all_steps = list(field(p, "steps"))
    positions = {id(s): i for i, s in enumerate(all_steps)}
    order = [positions[id(s)] for s in steps]
    assert order == sorted(order)