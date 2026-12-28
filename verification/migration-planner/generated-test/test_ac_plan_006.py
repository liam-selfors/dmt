# hotdocs-criterion: sha256:2b549ea7155cb55e0c2e0701aa3de886a273772486b16956de104994e0d0d727
import dataclasses
import importlib.util
import sys
from pathlib import Path

import migration_planner


WARNING = "drop_table changes are skipped when selecting"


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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, module_name)


def _make_dialect(dialect_core):
    base = dialect_core.BaseDialect

    class DuckdbDialect(base):
        name = "duckdb"
        variant = None
        capabilities = dataclasses.replace(base.capabilities, dialect="duckdb")

    return DuckdbDialect()


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _entity(mt, name, columns):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        schema="core",
        columns=columns,
        original_file_path="models/" + name + ".yml",
    )


def _table(mt, name, columns):
    return mt.Node(
        unique_id="table.core." + name,
        resource_type="table",
        package=None,
        name=name,
        schema="core",
        columns=columns,
        original_file_path=None,
    )


def _catalog_column(mt, name, logical, physical):
    return mt.Column(name=name, type=logical, meta={"physical_type": physical})


def test_ac_plan_006_select_skips_drop_table_and_warns():
    mt = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")
    dialect = _make_dialect(dialect_core)

    desired_y = _entity(
        mt,
        "y",
        [mt.Column(name="id", type="integer"), mt.Column(name="note", type="string")],
    )
    manifest = _manifest(mt, {"entity.shop.y": desired_y}, "shop")

    catalog = _manifest(
        mt,
        {
            "table.core.x": _table(
                mt, "x", [_catalog_column(mt, "id", "integer", "INTEGER")]
            ),
            "table.core.y": _table(
                mt, "y", [_catalog_column(mt, "id", "integer", "INTEGER")]
            ),
        },
        None,
    )

    previous = _manifest(
        mt,
        {
            "entity.shop.x": _entity(mt, "x", [mt.Column(name="id", type="integer")]),
            "entity.shop.y": _entity(mt, "y", [mt.Column(name="id", type="integer")]),
        },
        "shop",
    )

    p = migration_planner.plan(
        manifest, catalog, dialect, previous=previous, select=["entity.shop.y"]
    )

    steps = list(field(p, "steps"))
    assert steps, "expected the add_column step on core.y"
    for step in steps:
        assert field(step, "kind") == "add_column"
        assert field(step, "relation_key") == "core.y"
        assert field(step, "unique_id") == "entity.shop.y"
        assert field(step, "kind") != "drop_table"

    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    assert field(groups[0], "kind") == "add_column"
    assert field(groups[0], "unique_id") == "entity.shop.y"

    warnings = list(field(p, "warnings"))
    assert WARNING in warnings