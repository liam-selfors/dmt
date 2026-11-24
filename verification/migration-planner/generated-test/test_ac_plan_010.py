# hotdocs-criterion: sha256:ff8412bd0f735dda53486b703969ec93435ee3231004289fcca0e6cfc7da91a9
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


def _node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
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
        "original_file_path": original_file_path,
    }


def _column(type_text, meta):
    return {
        "name": "note",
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


def test_widening_string_column_yields_one_safe_alter_column_type_step():
    manifest_types = _dep("manifest-types")
    dialect_core = _dep("dialect-core")

    manifest_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.t": _node(
                "entity.shop.t", "entity", "shop",
                [_column("string(40)", {})], "models/t.yml",
            )
        },
    }
    catalog_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.t": _node(
                "table.core.t", "table", None,
                [_column("string(20)", {"physical_type": "VARCHAR(20)"})], None,
            )
        },
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)
    catalog = manifest_types.manifest_from_dict(catalog_dict)

    dialect = dialect_core.BaseDialect()
    p = migration_planner.plan(manifest, catalog, dialect)

    steps = list(field(p, "steps"))
    alter_steps = [s for s in steps if field(s, "kind") == "alter_column_type"]
    assert len(alter_steps) == 1, [field(s, "kind") for s in steps]
    step = alter_steps[0]
    assert field(step, "classification") == "safe"

    ref_dialect = dialect_core.BaseDialect()
    ref_dialect.bind(manifest)
    m_node = manifest.nodes["entity.shop.t"]
    c_node = catalog.nodes["table.core.t"]
    expected = ref_dialect.alter_column_type(m_node, m_node.columns[0], old=c_node.columns[0])
    assert len(expected) == 1
    assert field(step, "sql") == expected[0]
    assert field(step, "sql") == "ALTER TABLE core.t ALTER COLUMN note SET DATA TYPE VARCHAR(40)"