# hotdocs-criterion: sha256:cf433240abdc4a1f0fe0e5c8b7ee87411902315a04d0153ce15b9a0b0a3a54fb
import importlib.util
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, nullable):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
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


def _manifest_dict(mt, nodes):
    return {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def test_ac_plan_006_select_skips_drop_table_with_warning():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    id_col = lambda: _column("id", "bigint", False)

    previous = mt.manifest_from_dict(
        _manifest_dict(
            mt,
            [
                _entity("x", [id_col()]),
                _entity("y", [id_col()]),
            ],
        )
    )
    manifest = mt.manifest_from_dict(
        _manifest_dict(
            mt,
            [
                _entity("y", [id_col(), _column("name", "string", True)]),
            ],
        )
    )

    catalog_dialect = dc.BaseDialect()
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "x", "comment": None},
            {"table_schema": "core", "table_name": "y", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "x",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "BIGINT",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "y",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "BIGINT",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
    }
    catalog = catalog_dialect.build_catalog(rows)

    dialect = dc.BaseDialect()
    p = migration_planner.plan(
        manifest,
        catalog,
        dialect,
        previous=previous,
        select=["entity.shop.y"],
        repo_root=str(_gen_dir().parent),
    )

    steps = list(field(p, "steps"))
    assert steps, "expected the add_column change on core.y to be planned"
    for step in steps:
        assert field(step, "kind") == "add_column", field(step, "kind")
        assert field(step, "relation_key") == "core.y"
        assert field(step, "unique_id") == "entity.shop.y"

    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    assert field(groups[0], "kind") == "add_column"

    assert not any(field(s, "kind") == "drop_table" for s in steps)

    warnings = list(field(p, "warnings"))
    expected = "drop_table changes are skipped when selecting"
    assert any(expected in w for w in warnings), warnings