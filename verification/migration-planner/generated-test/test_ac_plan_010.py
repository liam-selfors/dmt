# hotdocs-criterion: sha256:44e62fe98c04b963c5465ec99107897cc8a2ec927cb91c9bb43574456a9b21e4
import copy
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


def _dep(slug):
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


def _build():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    desired_col = mt.Column(name="note", type="string(40)", nullable=True)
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
        name="note",
        type="string(20)",
        nullable=True,
        meta={"physical_type": "VARCHAR(20)"},
    )
    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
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
    return mt, dc, manifest, catalog


def test_ac_plan_010_widening_string_is_one_safe_alter_column_type_step():
    mt, dc, manifest, catalog = _build()

    expected_dialect = dc.BaseDialect()
    expected_manifest = copy.deepcopy(manifest)
    expected_catalog = copy.deepcopy(catalog)
    expected_dialect.bind(expected_manifest)
    exp_node = expected_manifest.nodes["entity.shop.t"]
    exp_col = exp_node.columns[0]
    old_col = expected_catalog.nodes["table.core.t"].columns[0]
    expected_sql = expected_dialect.alter_column_type(exp_node, exp_col, old=old_col)
    assert isinstance(expected_sql, list) and len(expected_sql) >= 1

    p = migration_planner.plan(manifest, catalog, dc.BaseDialect())

    steps = list(field(p, "steps"))
    alter_steps = [s for s in steps if field(s, "kind") == "alter_column_type"]
    assert len(alter_steps) == 1, [
        (field(s, "kind"), field(s, "sql")) for s in steps
    ]
    step = alter_steps[0]
    assert field(step, "classification") == "safe"
    assert field(step, "sql") in expected_sql
    assert len(expected_sql) == 1
    assert field(step, "sql") == expected_sql[0]