# hotdocs-criterion: sha256:c9b06f2b8e427bfdaf21e8332c5db21b9177a73e4fe9a3b26705a7b1e2e49823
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
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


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


def _node(unique_id, resource_type, package, name, columns, original_file_path):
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
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def test_ac_plan_010_widening_string_is_one_safe_alter_column_type_step():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.t": _node(
                "entity.shop.t",
                "entity",
                "shop",
                "t",
                [_column("note", "string(40)")],
                "models/t.yml",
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
                "table.core.t",
                "table",
                None,
                "t",
                [_column("note", "string(20)", physical="VARCHAR(20)")],
                None,
            )
        },
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)
    catalog = manifest_types.manifest_from_dict(catalog_dict)

    dialect = dialect_core.BaseDialect()
    p = migration_planner.plan(manifest, catalog, dialect)

    # Expected SQL from the dialect's own alter_column_type renderer.
    ref_dialect = dialect_core.BaseDialect()
    ref_dialect.bind(manifest)
    entity = manifest.nodes["entity.shop.t"] if not isinstance(manifest.nodes["entity.shop.t"], dict) else manifest.nodes["entity.shop.t"]
    cat_node = catalog.nodes["table.core.t"]
    new_col = field(entity, "columns")[0]
    old_col = field(cat_node, "columns")[0]
    expected = ref_dialect.alter_column_type(entity, new_col, old=old_col)
    assert expected == ["ALTER TABLE core.t ALTER COLUMN note SET DATA TYPE VARCHAR(40)"]

    steps = list(field(p, "steps"))
    alter_steps = [s for s in steps if field(s, "kind") == "alter_column_type"]
    assert len(alter_steps) == 1, [
        (field(s, "kind"), field(s, "sql")) for s in steps
    ]
    step = alter_steps[0]
    assert field(step, "classification") == "safe"
    assert field(step, "sql") == expected[0]
    assert field(step, "unique_id") == "entity.shop.t"