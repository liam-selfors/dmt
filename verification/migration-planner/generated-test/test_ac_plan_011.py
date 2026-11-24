# hotdocs-criterion: sha256:6aaf52a05b58d27c5f6605aacc19365e88baf598c598a3b7c8d9a82eb86723c2
import dataclasses
import importlib.util
import os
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


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PHYS = {"integer": "INTEGER", "string": "VARCHAR"}


def col(name, type_, renamed_from=None, catalog=False):
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": PHYS[type_]} if catalog else {},
        "renamed_from": renamed_from,
    }


def idx(name, columns):
    return {"name": name, "columns": list(columns), "unique": False}


def node(unique_id, resource_type, package, name, columns, indexes, catalog):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": indexes, "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None if catalog else "models/" + name + ".yml",
    }


def metadata():
    return {"dmt_schema_version": 1, "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"}


def build_inputs(mt):
    catalog = {
        "metadata": metadata(), "project_name": None, "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.orders": node(
                "table.core.orders", "table", None, "orders",
                [col("id", "integer", catalog=True), col("note", "string", catalog=True),
                 col("legacy", "string", catalog=True)],
                [idx("ix_note", ["note"]), idx("ix_old", ["legacy"])], True),
            "table.core.items": node(
                "table.core.items", "table", None, "items",
                [col("id", "integer", catalog=True), col("sku", "string", catalog=True)],
                [idx("ix_sku", ["sku"])], True),
        },
    }
    manifest = {
        "metadata": metadata(), "project_name": "shop", "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": node(
                "entity.shop.orders", "entity", "shop", "orders",
                [col("id", "integer"), col("memo", "string", renamed_from="note")],
                [idx("ix_note", ["memo"]), idx("ix_new", ["id"])], False),
            "entity.shop.items": node(
                "entity.shop.items", "entity", "shop", "items",
                [col("id", "integer"), col("sku", "string"), col("qty", "integer")],
                [idx("ix_sku", ["sku"])], False),
        },
    }
    return mt.manifest_from_dict(manifest), mt.manifest_from_dict(catalog)


def classify(step):
    sql = (field(step, "sql") or "").strip()
    up = sql.upper()
    phase = field(step, "phase")
    m = re.match(r"^DROP\s+INDEX\s+(?:IF\s+EXISTS\s+)?([^\s;]+)", sql, re.I)
    if m:
        name = m.group(1).split(".")[-1].strip('"')
        return ("drop_index", name, phase)
    m = re.match(r"^CREATE\s+(?:UNIQUE\s+)?INDEX\s+([^\s]+)\s+ON\s+[^\s(]+\s*\(([^)]*)\)", sql, re.I)
    if m:
        name = m.group(1).split(".")[-1].strip('"')
        cols = tuple(c.strip().strip('"') for c in m.group(2).split(","))
        return ("create_index", name, cols, phase)
    if "RENAME COLUMN" in up:
        return ("rename_column", phase)
    if "DROP COLUMN" in up:
        return ("drop_column", phase)
    return None


def steps_for(p, rel):
    return [s for s in field(p, "steps") if field(s, "relation_key") == rel]


def run_plan(dialect):
    mt = _load_dep("manifest-types")
    manifest, catalog = build_inputs(mt)
    return migration_planner.plan(manifest, catalog, dialect)


def test_index_blocks_alter_drops_and_recreates_indexes():
    dc = _load_dep("dialect-core")

    class Dx(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(self.capabilities, index_blocks_alter=True)

    p = run_plan(Dx())
    orders = [c for c in (classify(s) for s in steps_for(p, "core.orders")) if c is not None]
    assert orders == [
        ("drop_index", "ix_note", "drop_constraint"),
        ("drop_index", "ix_old", "drop_constraint"),
        ("rename_column", "rename"),
        ("create_index", "ix_note", ("memo",), "index"),
        ("create_index", "ix_new", ("id",), "index"),
        ("drop_column", "drop"),
    ], orders

    orders_steps = steps_for(p, "core.orders")
    rename_steps = [s for s in orders_steps if "RENAME COLUMN" in field(s, "sql").upper()]
    assert len(rename_steps) == 1
    assert "note" in field(rename_steps[0], "sql") and "memo" in field(rename_steps[0], "sql")
    drop_col = [s for s in orders_steps if "DROP COLUMN" in field(s, "sql").upper()]
    assert len(drop_col) == 1 and "legacy" in field(drop_col[0], "sql")

    items = steps_for(p, "core.items")
    assert len(items) == 1, [field(s, "sql") for s in items]
    assert field(items[0], "kind") == "add_column"
    assert "qty" in field(items[0], "sql")


def test_base_dialect_index_steps_come_from_diff():
    dc = _load_dep("dialect-core")
    p = run_plan(dc.BaseDialect())
    orders = [c for c in (classify(s) for s in steps_for(p, "core.orders")) if c is not None]

    rename_positions = [i for i, c in enumerate(orders) if c[0] == "rename_column"]
    assert len(rename_positions) == 1, orders
    rpos = rename_positions[0]

    drops = [(i, c) for i, c in enumerate(orders) if c[0] == "drop_index"]
    for i, c in drops:
        if c[1] in ("ix_note", "ix_old"):
            assert i > rpos, orders

    drop_names = sorted(c[1] for _, c in drops)
    assert drop_names == ["ix_note", "ix_old"], orders
    ix_old = [c for _, c in drops if c[1] == "ix_old"]
    assert ix_old[0][2] == "drop", orders

    creates = sorted((c[1], c[2]) for c in orders if c[0] == "create_index")
    assert creates == [("ix_new", ("id",)), ("ix_note", ("memo",))], orders