# hotdocs-criterion: sha256:3cb9cc7bdfc73ee7c092b1a50fe8f6a2b9888c84c7d2a413d20ff5f5b3c4bee1
"""AC-DIFF-023: an identity difference on a matched column yields no change
(not even alter_column_default) and the warning
"cannot change identity of core.orders.id"."""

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
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def test_ac_diff_023_identity_difference_warns_and_makes_no_change():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")

    desired_column = mt.Column(
        name="id",
        type="integer",
        nullable=True,
        default=None,
        identity=False,
    )
    entity = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[desired_column],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": entity},
    )

    catalog_column = mt.Column(
        name="id",
        type="integer",
        nullable=True,
        default="nextval('s')",
        identity=True,
        meta={"physical_type": "INTEGER"},
    )
    table = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        columns=[catalog_column],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": table},
    )

    dialect = dc.BaseDialect()

    result = diff_engine.diff(
        manifest, catalog, dialect, {"entity.shop.orders": {}}
    )

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))

    assert changes == [], "expected no change, got: " + repr(
        [(field(c, "kind"), field(c, "column")) for c in changes]
    )
    expected = "cannot change identity of core.orders.id"
    assert any(expected in str(w) for w in warnings), (
        "expected warning " + repr(expected) + " in " + repr(warnings)
    )