# hotdocs-criterion: sha256:d47500ed2d8bcbacb140663f12fd40c2655cce35ba08b0cc5cc905f4176455dc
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


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _build():
    mt = _dep("manifest-types")
    core = _dep("dialect-core")

    desired_x = mt.Column(
        name="x", type="string", nullable=False, default="'A'",
        identity=False, description="X col",
    )
    desired_y = mt.Column(
        name="y", type="integer", nullable=True, default=None,
        identity=True, description="",
    )
    entity = mt.Node(
        unique_id="entity.shop.t", resource_type="entity", package="shop",
        name="t", database=None, schema="core", source_name=None,
        description="T2", columns=[desired_x, desired_y],
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": entity},
    )

    cat_x = mt.Column(
        name="x", type="string", nullable=True, default="'a'",
        identity=False, description="", meta={"physical_type": "VARCHAR"},
    )
    cat_y = mt.Column(
        name="y", type="integer", nullable=True, default=None,
        identity=False, description="", meta={"physical_type": "INTEGER"},
    )
    table = mt.Node(
        unique_id="table.core.t", resource_type="table", package=None,
        name="t", database=None, schema="core", source_name=None,
        description="T", columns=[cat_x, cat_y], original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(), project_name=None, target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": table},
    )

    dialect = core.BaseDialect()
    assert field(dialect.capabilities, "comments") is True
    return manifest, catalog, dialect


def test_ac_diff_005_matched_column_changes_and_identity_warning():
    manifest, catalog, dialect = _build()
    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))
    kinds = [field(c, "kind") for c in changes]

    nullable = [c for c in changes if field(c, "kind") == "alter_column_nullable"]
    assert len(nullable) == 1, kinds
    assert field(nullable[0], "column") == "x"
    assert field(field(nullable[0], "detail"), "nullable") is False

    col_comment = [c for c in changes if field(c, "kind") == "alter_column_comment"]
    assert len(col_comment) == 1, kinds
    assert field(col_comment[0], "column") == "x"

    assert "alter_table_comment" in kinds, kinds

    # Defaults "'a'" and "'A'" are equal case-insensitively; identity column y
    # gets no default change either.
    assert "alter_column_default" not in kinds, kinds

    # The identity difference produces no change for y.
    assert not [c for c in changes if field(c, "column") == "y"], kinds

    assert any("cannot change identity of core.t.y" in w for w in warnings), warnings