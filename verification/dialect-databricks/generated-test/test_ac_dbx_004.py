# hotdocs-criterion: sha256:2280050ce3387f03b328eb7e8ffc419bfd2c9df30cd67d2e30c8a1f07a5c7509
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_databricks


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
        p for p in Path(dialect_databricks.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build():
    d = dialect_databricks.dialect()
    mt = _manifest_types()
    note = mt.Column(name="note", type="string", description="n")
    node = mt.Node(
        unique_id="entity.main.orders",
        resource_type="entity",
        package="main",
        name="orders",
        database="main",
        schema="core",
        columns=[note],
        grants=[
            mt.Grant(privilege="select", to=["analysts"]),
            mt.Grant(privilege="update", to=["etl"]),
        ],
        original_file_path="models/orders.yml",
    )
    return d, node, note


def test_ac_dbx_004_comment_column():
    d, node, note = _build()
    assert list(d.comment_column(node, note)) == [
        "ALTER TABLE main.core.orders ALTER COLUMN note COMMENT 'n'"
    ]


def test_ac_dbx_004_grant():
    d, node, note = _build()
    select_grant, update_grant = node.grants
    assert list(d.grant(node, select_grant)) == [
        "GRANT SELECT ON TABLE main.core.orders TO `analysts`"
    ]
    assert list(d.grant(node, update_grant)) == [
        "GRANT MODIFY ON TABLE main.core.orders TO `etl`"
    ]


def test_ac_dbx_004_alter_column_type_unsupported():
    d, node, note = _build()
    with pytest.raises(ValueError) as excinfo:
        d.alter_column_type(node, note)
    names = [cls.__name__ for cls in type(excinfo.value).__mro__]
    assert "UnsupportedOperation" in names