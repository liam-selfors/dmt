# hotdocs-criterion: sha256:ad8bf4cf25caf51569ce880754a214aae76ac4f7cb23bd3c9cab626bf079b4d9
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


def _build():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    desired_col = mt.Column(name="note", type="string(40)")
    entity = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[desired_col],
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": entity},
    )

    catalog_col = mt.Column(
        name="note", type="string(20)", meta={"physical_type": "VARCHAR(20)"}
    )
    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        description="",
        columns=[catalog_col],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": table},
    )
    return mt, dc, manifest, catalog, entity, desired_col, catalog_col


def test_ac_plan_010_widening_string_is_one_safe_alter_column_type_step():
    mt, dc, manifest, catalog, entity, desired_col, catalog_col = _build()

    dialect = dc.BaseDialect()
    p = migration_planner.plan(manifest, catalog, dialect)

    steps = list(field(p, "steps"))
    alter_steps = [s for s in steps if field(s, "kind") == "alter_column_type"]
    assert len(alter_steps) == 1, [
        (field(s, "kind"), field(s, "sql")) for s in steps
    ]
    step = alter_steps[0]
    assert field(step, "classification") == "safe"

    reference = dc.BaseDialect().bind(manifest)
    expected = reference.alter_column_type(entity, desired_col, old=catalog_col)
    assert isinstance(expected, list)
    assert len(expected) == 1
    assert field(step, "sql") == expected[0]
    assert expected[0] == "ALTER TABLE core.t ALTER COLUMN note SET DATA TYPE VARCHAR(40)"