# hotdocs-criterion: sha256:ee423b2904d16308af61090af0ae9639fdffb2a6fa788a4f2fc38b89cc2f47eb
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


def _build():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "comments") is True

    def manifest(project_name, nodes):
        return mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=project_name,
            target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes=nodes,
        )

    cat_x = mt.Column(name="x", type="string", nullable=True, default="'a'",
                      identity=False, description="", meta={"physical_type": "VARCHAR"})
    cat_x.default_printed = "'a'"
    cat_y = mt.Column(name="y", type="integer", nullable=False, default=None,
                      identity=True, description="", meta={"physical_type": "INTEGER"})
    cat_node = mt.Node(
        unique_id="table.core.t", resource_type="table", package=None, name="t",
        database=None, schema="core", description="T", columns=[cat_x, cat_y],
        original_file_path=None,
    )
    catalog = manifest(None, {"table.core.t": cat_node})

    des_x = mt.Column(name="x", type="string", nullable=False, default="'A'",
                      identity=False, description="X col")
    des_y = mt.Column(name="y", type="integer", nullable=False, default=None,
                      identity=False, description="")
    ent = mt.Node(
        unique_id="entity.shop.t", resource_type="entity", package="shop", name="t",
        database=None, schema="core", description="T2", columns=[des_x, des_y],
        original_file_path="models/t.yml",
    )
    desired = manifest("shop", {"entity.shop.t": ent})

    return desired, catalog, dialect


def test_ac_diff_005_matched_column_changes_and_identity_warning():
    desired, catalog, dialect = _build()
    result = diff_engine.diff(desired, catalog, dialect, {"entity.shop.t": {}})

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))
    kinds = [field(c, "kind") for c in changes]

    nullable = [c for c in changes if field(c, "kind") == "alter_column_nullable"]
    assert len(nullable) == 1, kinds
    assert field(nullable[0], "column") == "x"
    assert field(field(nullable[0], "detail"), "nullable") is False

    col_comments = [c for c in changes if field(c, "kind") == "alter_column_comment"]
    assert len(col_comments) == 1, kinds
    assert field(col_comments[0], "column") == "x"

    table_comments = [c for c in changes if field(c, "kind") == "alter_table_comment"]
    assert len(table_comments) == 1, kinds

    assert "alter_column_default" not in kinds, kinds

    # identity difference produces no change for y
    for c in changes:
        assert field(c, "column") != "y", kinds

    assert any("cannot change identity of core.t.y" in w for w in warnings), warnings