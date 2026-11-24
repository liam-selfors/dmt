# hotdocs-criterion: sha256:764325cc0596b851a25c21db71d7b0dcc782472a7ac8448b3477c8e30d4cadd3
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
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
    mt = _load_dependency("manifest-types")
    new_col = mt.Column(
        name="note",
        type="string(20)",
        nullable=True,
        default="'b'",
        identity=False,
        description="",
    )
    old_col = mt.Column(
        name="note",
        type="string(20)",
        nullable=True,
        default="'a'",
        identity=False,
        description="",
    )
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Orders",
        columns=[new_col],
        physical={},
        original_file_path="models/orders.yml",
    )
    return node, new_col, old_col


def test_ac_tsql_004_renderer_overrides():
    d = dialect_tsql.dialect()
    node, new_col, old_col = _build()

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