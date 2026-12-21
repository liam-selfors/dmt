# hotdocs-criterion: sha256:4f85d8016c72d6c70fd73d9a1b6679b3d326593079a0e3c6355bb506b2999c40
import importlib.util
import os
import sys
from pathlib import Path

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(mt, default):
    return mt.Column(
        name="note",
        type="string(20)",
        nullable=True,
        default=default,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _node(mt, column):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Orders",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[column],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def test_ac_tsql_004_renderer_overrides():
    mt = _load_dependency("manifest-types")
    d = dialect_tsql.dialect()

    new_col = _column(mt, "'b'")
    old_col = _column(mt, "'a'")
    node = _node(mt, new_col)

    assert list(d.add_column(node, new_col)) == [
        "ALTER TABLE core.orders ADD note NVARCHAR(20) CONSTRAINT df_orders_note DEFAULT 'b' NULL"
    ]

    assert list(d.alter_column_default(node, new_col, old=old_col)) == [
        "ALTER TABLE core.orders DROP CONSTRAINT df_orders_note",
        "ALTER TABLE core.orders ADD CONSTRAINT df_orders_note DEFAULT 'b' FOR note",
    ]

    assert list(d.rename_column(node, "note", "memo")) == [
        "EXEC sp_rename 'core.orders.note', 'memo', 'COLUMN'"
    ]

    assert list(d.drop_index(node, "ix_x")) == ["DROP INDEX ix_x ON core.orders"]

    comments = list(d.comment_table(node))
    assert len(comments) == 1
    stmt = comments[0]
    assert "sp_updateextendedproperty" in stmt
    assert "sp_addextendedproperty" in stmt
    assert "N'MS_Description'" in stmt

    assert list(d.create_schema("core")) == [
        "IF SCHEMA_ID('core') IS NULL EXEC('CREATE SCHEMA core')"
    ]