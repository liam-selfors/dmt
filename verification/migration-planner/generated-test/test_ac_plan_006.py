# hotdocs-criterion: sha256:90089354bed5910357651be4c7182dabd8bb7f54c0c72a49cbf05931a8fb852a
"""AC-PLAN-006: with `select`, drop_table changes are skipped (with a warning)
and only the selected entity's changes are planned."""

import importlib.util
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text="integer"):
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


def _entity(name, columns):
    return {
        "unique_id": "entity.shop." + name,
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


def _manifest(mt, nodes):
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def _col_row(table, name, pos):
    return {
        "table_schema": "core",
        "table_name": table,
        "column_name": name,
        "ordinal_position": pos,
        "data_type": "INTEGER",
        "is_nullable": "YES",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def test_select_skips_drop_table_and_plans_only_selected_changes():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    # Desired: only core.y, which gains column "extra".
    manifest = _manifest(mt, [_entity("y", [_column("id"), _column("extra")])])

    # Previous apply managed both core.x and core.y, so core.x must be dropped.
    previous = _manifest(
        mt,
        [
            _entity("x", [_column("id")]),
            _entity("y", [_column("id")]),
        ],
    )

    # Actual catalog: core.x and core.y (y without "extra").
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "x", "comment": None},
            {"table_schema": "core", "table_name": "y", "comment": None},
        ],
        "columns": [
            _col_row("x", "id", 1),
            _col_row("y", "id", 1),
        ],
        "key_constraints": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
    }
    catalog = dc.BaseDialect().build_catalog(rows)

    dialect = dc.BaseDialect()

    p = migration_planner.plan(
        manifest,
        catalog,
        dialect,
        previous=previous,
        select=["entity.shop.y"],
    )

    steps = list(field(p, "steps"))
    kinds = [field(s, "kind") for s in steps]
    assert kinds == ["add_column"], kinds

    step = steps[0]
    assert field(step, "unique_id") == "entity.shop.y"
    assert field(step, "relation_key") == "core.y"
    reasons = field(step, "reasons")
    assert [field(r, "column") for r in reasons] == ["extra"]

    assert all(field(s, "kind") != "drop_table" for s in steps)

    warnings = list(field(p, "warnings"))
    assert any(
        "drop_table changes are skipped when selecting" in w for w in warnings
    ), warnings