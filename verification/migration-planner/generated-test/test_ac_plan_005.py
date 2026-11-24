# hotdocs-criterion: sha256:b966958fb848038b28431dc80770974782188832a06d8080c985dd7ed5ef0734
import dataclasses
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
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            return p
    raise RuntimeError("no gen directory above migration_planner")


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


def _make_lake_dialect_class(dialect_core):
    class LakeDialect(dialect_core.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            base_caps = self.capabilities
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                base_caps, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            raise dialect_core.UnsupportedOperation(
                "alter_column_type not supported on lake"
            )

    return LakeDialect


def _column(manifest_types, name, type_text, physical=None):
    meta = {"physical_type": physical} if physical else {}
    return manifest_types.Column(name=name, type=type_text, nullable=True, meta=meta)


def _manifest(manifest_types):
    node = manifest_types.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[
            _column(manifest_types, "id", "bigint"),
            _column(manifest_types, "amount", "decimal(12,2)"),
        ],
        original_file_path="models/t.yml",
    )
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def _catalog(manifest_types):
    node = manifest_types.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[
            _column(manifest_types, "id", "bigint", "BIGINT"),
            _column(manifest_types, "amount", "decimal(10,2)", "DECIMAL(10,2)"),
        ],
        original_file_path=None,
    )
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def test_unsupported_alter_type_becomes_destructive_rebuild():
    dialect_core = _dep("dialect-core")
    manifest_types = _dep("manifest-types")
    LakeDialect = _make_lake_dialect_class(dialect_core)

    manifest = _manifest(manifest_types)
    catalog = _catalog(manifest_types)
    dialect = LakeDialect()
    assert dialect.capabilities.alter_type is False

    p = migration_planner.plan(manifest, catalog, dialect)

    expected_dialect = LakeDialect().bind(manifest)
    expected_sql = expected_dialect.rebuild_table(
        catalog.nodes["table.core.t"], manifest.nodes["entity.shop.t"], {}
    )
    assert len(expected_sql) > 0

    steps = [s for s in field(p, "steps") if field(s, "phase") != "create_schema"]
    assert len(steps) == len(expected_sql)
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
        assert field(s, "relation_key") == "core.t"
        assert field(s, "unique_id") == "entity.shop.t"
    assert [field(s, "sql") for s in steps] == list(expected_sql)

    summary = field(p, "summary")
    assert summary["destructive"] == 1
    assert summary["additive"] == 0
    assert summary["safe"] == 0
    assert field(p, "has_destructive") is True

    warnings = field(p, "warnings")
    assert any(
        "core.t" in str(w) and "alter_column_type not supported on lake" in str(w)
        for w in warnings
    ), warnings