# hotdocs-criterion: sha256:c3a9031b6223e17091a902ae58a87f4568d28e10e5f856241d99a30e9cd07459
"""AC-DBX-004: Databricks comment_column, grant and alter_column_type overrides (R-DBX-003)."""
import importlib.util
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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_node():
    mt = _manifest_types()
    note = mt.Column(name="note", type="string", description="n")
    grants = [
        mt.Grant(privilege="select", to=["analysts"]),
        mt.Grant(privilege="update", to=["etl"]),
    ]
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database="main",
        schema="core",
        columns=[note],
        grants=grants,
        original_file_path="models/orders.yml",
    )
    return node, note, grants


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


def test_ac_dbx_004_comment_grant_and_alter_type():
    d = dialect_databricks.dialect()
    node, note, grants = _build_node()

    assert list(d.comment_column(node, note)) == [
        "ALTER TABLE main.core.orders ALTER COLUMN note COMMENT 'n'"
    ]

    assert list(d.grant(node, grants[0])) == [
        "GRANT SELECT ON TABLE main.core.orders TO `analysts`"
    ]
    assert list(d.grant(node, grants[1])) == [
        "GRANT MODIFY ON TABLE main.core.orders TO `etl`"
    ]

    with pytest.raises(ValueError) as excinfo:
        d.alter_column_type(node, note)
    assert _is_unsupported(excinfo.value), (
        "expected UnsupportedOperation, got " + type(excinfo.value).__name__
    )