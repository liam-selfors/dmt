# hotdocs-criterion: sha256:26b8c2a6a0c6f9bb32fd009d5cee5af6f1bce7e3e3fec4978b9c0c7ad452c38f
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
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, catalog=False):
    c = {
        "name": name, "type": "integer", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }
    if catalog:
        c["meta"] = {"physical_type": "INTEGER"}
    return c


def _node(unique_id, resource_type, package, indexes, catalog):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": "orders", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column(n, catalog) for n in ("id", "amount", "customer_id")],
        "primary_key": None, "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": indexes, "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None if catalog else "models/orders.yml",
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


def _index_name(step):
    sql = field(step, "sql")
    kind = field(step, "kind")
    if kind == "drop_index":
        m = re.search(r"DROP\s+INDEX\s+(?:\S+\.)?\"?([A-Za-z_][A-Za-z0-9_]*)\"?", sql, re.I)
    else:
        m = re.search(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+\"?([A-Za-z_][A-Za-z0-9_]*)\"?", sql, re.I)
    assert m, sql
    return m.group(1)


def _index_columns(step):
    sql = field(step, "sql")
    m = re.search(r"\(([^)]*)\)\s*$", sql.strip())
    assert m, sql
    return [c.strip().strip('"') for c in m.group(1).split(",")]


def test_ac_plan_017_replaced_index_dropped_before_recreated():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    catalog = _manifest(mt, None, {
        "table.core.orders": _node(
            "table.core.orders", "table", None,
            [
                {"name": "ix_amt", "columns": ["amount"], "unique": False},
                {"name": "ix_gone", "columns": ["customer_id"], "unique": False},
            ],
            True,
        ),
    })
    manifest = _manifest(mt, "shop", {
        "entity.shop.orders": _node(
            "entity.shop.orders", "entity", "shop",
            [
                {"name": "ix_amt", "columns": ["amount", "customer_id"], "unique": False},
                {"name": "ix_cust", "columns": ["customer_id"], "unique": False},
            ],
            False,
        ),
    })

    p = migration_planner.plan(manifest, catalog, dc.BaseDialect())
    steps = [
        s for s in field(p, "steps")
        if field(s, "unique_id") == "entity.shop.orders"
        or field(s, "relation_key") == "core.orders"
    ]

    got = [(field(s, "phase"), field(s, "kind"), _index_name(s)) for s in steps]
    assert got == [
        ("drop_constraint", "drop_index", "ix_amt"),
        ("index", "add_index", "ix_amt"),
        ("index", "add_index", "ix_cust"),
        ("drop", "drop_index", "ix_gone"),
    ], got

    by_name = {}
    for i, s in enumerate(steps):
        by_name.setdefault((field(s, "kind"), _index_name(s)), []).append(i)
    assert len(by_name[("drop_index", "ix_amt")]) == 1
    assert len(by_name[("add_index", "ix_amt")]) == 1
    assert by_name[("drop_index", "ix_amt")][0] < by_name[("add_index", "ix_amt")][0]

    assert _index_columns(steps[1]) == ["amount", "customer_id"]
    assert _index_columns(steps[2]) == ["customer_id"]