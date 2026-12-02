# hotdocs-criterion: sha256:4300b6e460798c7d4b428976df60059f5012bc36712f5be974e203a333dc033b
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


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


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def test_ac_diff_005_column_and_table_alterations_and_identity_warning():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "comments") is True

    desired_node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="T2",
        columns=[
            mt.Column(
                name="x",
                type="string",
                nullable=False,
                default="'A'",
                identity=False,
                description="X col",
            ),
            mt.Column(
                name="y",
                type="bigint",
                nullable=True,
                default=None,
                identity=True,
                description="",
            ),
        ],
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": desired_node},
    )

    catalog_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="T",
        columns=[
            mt.Column(
                name="x",
                type="string",
                nullable=True,
                default="'a'",
                identity=False,
                description="",
                meta={"physical_type": "VARCHAR"},
            ),
            mt.Column(
                name="y",
                type="bigint",
                nullable=True,
                default=None,
                identity=False,
                description="",
                meta={"physical_type": "BIGINT"},
            ),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": catalog_node},
    )

    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    changes = list(field(result, "changes"))
    kinds = [field(c, "kind") for c in changes]

    nullable_changes = [
        c for c in changes
        if field(c, "kind") == "alter_column_nullable" and field(c, "column") == "x"
    ]
    assert len(nullable_changes) == 1, kinds
    assert field(nullable_changes[0], "detail")["nullable"] is False

    col_comment = [
        c for c in changes
        if field(c, "kind") == "alter_column_comment" and field(c, "column") == "x"
    ]
    assert len(col_comment) == 1, kinds

    assert "alter_table_comment" in kinds, kinds

    assert "alter_column_default" not in kinds, kinds

    warnings = list(field(result, "warnings"))
    assert any("cannot change identity of core.t.y" in w for w in warnings), warnings