# hotdocs-criterion: sha256:c0b62b6733768b53160442b1ceb7fe8bcd549c8b9404b8800efaa89da8cd6b82
import dataclasses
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


def _load_dependency(slug):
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


def _column(name, type_, nullable=True):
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


def _entity_node():
    return {
        "unique_id": "entity.shop.customer",
        "resource_type": "entity",
        "package": "shop",
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("customer_id", "integer", nullable=False),
            _column("name", "string"),
        ],
        "primary_key": {
            "name": "pk_customer",
            "columns": ["customer_id"],
            "enforcement": "auto",
        },
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/customer.yml",
    }


def test_ac_plan_007_plan_to_dict_shape():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.customer": _entity_node()},
        }
    )
    catalog = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": None,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )

    base_caps = dialect_core.BaseDialect.capabilities

    class DuckDialect(dialect_core.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = dataclasses.replace(base_caps, dialect="duckdb")

    dialect = DuckDialect()

    p = migration_planner.plan(manifest, catalog, dialect)
    d = migration_planner.plan_to_dict(p)

    expected_keys = {
        "metadata",
        "project_name",
        "target_name",
        "adapter_type",
        "steps",
        "summary",
        "has_destructive",
        "enforcement",
        "warnings",
        "unmanaged",
    }
    assert isinstance(d, dict)
    assert set(d.keys()) == expected_keys

    assert field(d, "enforcement") == {"entity.shop.customer": {"pk_customer": "native"}}

    steps = field(d, "steps")
    assert len(steps) >= 1
    assert field(steps[0], "index") == 1