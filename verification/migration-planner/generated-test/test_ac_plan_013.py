# hotdocs-criterion: sha256:9848aeebcd7458f668ad6a5c1b0a1ccb11d380a3ab8eb0b529376ec0f061f1bf
import importlib.util
import os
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
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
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


def _column(name, type_text):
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
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, foreign_keys, path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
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
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _catalog_column(name):
    c = _column(name, "integer")
    c["meta"] = {"physical_type": "INTEGER"}
    return c


def _build():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    fk_old = {
        "name": "fk_old",
        "columns": ["id"],
        "ref_unique_id": "table.core.y",
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }
    catalog_dict = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.y": _node("table.core.y", "table", None, "y",
                                  [_catalog_column("id")], [], None),
            "table.core.z": _node("table.core.z", "table", None, "z",
                                  [_catalog_column("id")], [], None),
            "table.core.orders": _node("table.core.orders", "table", None, "orders",
                                       [_catalog_column("id")], [fk_old], None),
        },
    }
    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.y": _node("entity.shop.y", "entity", "shop", "y",
                                   [_column("id", "integer"), _column("note", "string")],
                                   [], "models/y.yml"),
            "entity.shop.z": _node("entity.shop.z", "entity", "shop", "z",
                                   [_column("id", "integer"), _column("note", "string")],
                                   [], "models/z.yml"),
            "entity.shop.orders": _node("entity.shop.orders", "entity", "shop", "orders",
                                        [_column("id", "integer")], [], "models/orders.yml"),
        },
    }
    catalog = mt.manifest_from_dict(catalog_dict)
    manifest = mt.manifest_from_dict(manifest_dict)
    dialect = dc.BaseDialect()
    return manifest, catalog, dialect


def test_select_y_plans_only_add_column_note():
    manifest, catalog, dialect = _build()
    p = migration_planner.plan(manifest, catalog, dialect, select=["entity.shop.y"])

    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "sql") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "add_column"
    assert field(step, "relation_key") == "core.y"
    assert field(step, "unique_id") == "entity.shop.y"
    assert "note" in field(step, "sql")
    reasons = field(step, "reasons")
    assert any(field(r, "column") == "note" for r in reasons)

    warnings = list(field(p, "warnings"))
    assert not any("drop_table changes are skipped when selecting" in w for w in warnings)

    enforcement = field(p, "enforcement")
    assert set(enforcement.keys()) == {"entity.shop.y"}


def test_select_orders_plans_only_drop_of_fk_old():
    manifest, catalog, dialect = _build()
    p = migration_planner.plan(manifest, catalog, dialect, select=["entity.shop.orders"])

    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "sql") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "drop_constraint"
    assert "fk_old" in field(step, "description")
    assert field(step, "sql") == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"