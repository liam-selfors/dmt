# hotdocs-criterion: sha256:8eff71318db0c63f85d66f02bd3304ffe926fc1ad5f80b85cfcc9fd46cebced4
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


REASON = "alter_column_type not supported on lake"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    dirs = []
    starts = [Path(migration_planner.__file__).resolve(), Path(__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in dirs:
                dirs.append(p)
            g = p / "gen"
            if g.is_dir() and g not in dirs:
                dirs.append(g)
    return dirs


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    if existing is not None:
        return existing
    raise AssertionError("dependency not found: " + slug)


def _make_lake_dialect(dialect_core):
    class LakeDialect(dialect_core.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            raise dialect_core.UnsupportedOperation(REASON)

    return LakeDialect


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _desired_node(mt):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="amount", type="decimal(12,2)", nullable=True, default=None)
        ],
        primary_key=None,
        original_file_path="models/t.yml",
    )


def _catalog_node(mt):
    return mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(
                name="amount",
                type="decimal(10,2)",
                nullable=True,
                default=None,
                meta={"physical_type": "DECIMAL(10,2)"},
            )
        ],
        primary_key=None,
        original_file_path=None,
    )


def test_ac_plan_005_unsupported_alter_becomes_rebuild():
    mt = _dep("manifest-types")
    dialect_core = _dep("dialect-core")
    LakeDialect = _make_lake_dialect(dialect_core)

    manifest = _manifest(mt, "shop", {"entity.shop.t": _desired_node(mt)})
    catalog = _manifest(mt, None, {"table.core.t": _catalog_node(mt)})

    expected_dialect = LakeDialect().bind(
        _manifest(mt, "shop", {"entity.shop.t": _desired_node(mt)})
    )
    expected_sql = list(
        expected_dialect.rebuild_table(_catalog_node(mt), _desired_node(mt), {})
    )
    assert expected_sql

    p = migration_planner.plan(manifest, catalog, LakeDialect())

    summary = field(p, "summary")
    assert summary["destructive"] == 1
    assert summary["additive"] == 0
    assert summary["safe"] == 0
    assert field(p, "has_destructive") is True

    steps = list(field(p, "steps"))
    t_steps = [s for s in steps if field(s, "relation_key") == "core.t"]
    assert t_steps
    for s in t_steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
        assert field(s, "unique_id") == "entity.shop.t"
    assert not any(field(s, "kind") == "alter_column_type" for s in steps)

    rebuild_sql = [field(s, "sql") for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_sql == expected_sql

    warnings = list(field(p, "warnings"))
    assert any(("core.t" in w) and (REASON in w) for w in warnings), warnings