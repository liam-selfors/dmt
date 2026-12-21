# hotdocs-criterion: sha256:8fbcc41de47966a9422ad69e66943ec465ba3229f623e96c11a55bb711b4a1ce
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_snowflake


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
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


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


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


@pytest.fixture
def setup():
    d = dialect_snowflake.dialect()
    mt = _load_dependency("manifest-types")
    col_removed = mt.Column(name="status", type="string(10)", default=None)
    col_set = mt.Column(name="status", type="string(10)", default="'x'")
    grant = mt.Grant(privilege="select", to=["analyst"])
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[col_removed],
        grants=[grant],
        physical={},
        original_file_path="models/orders.yml",
    )
    return d, node, col_removed, col_set, grant


def test_ac_snow_004_grant(setup):
    d, node, _, _, grant = setup
    assert list(d.grant(node, grant)) == [
        "GRANT SELECT ON TABLE core.orders TO ROLE analyst"
    ]


def test_ac_snow_004_revoke(setup):
    d, node, _, _, grant = setup
    assert list(d.revoke(node, grant)) == [
        "REVOKE SELECT ON TABLE core.orders FROM ROLE analyst"
    ]


def test_ac_snow_004_drop_default(setup):
    d, node, col_removed, _, _ = setup
    assert list(d.alter_column_default(node, col_removed)) == [
        "ALTER TABLE core.orders ALTER COLUMN status DROP DEFAULT"
    ]


def test_ac_snow_004_set_default_unsupported(setup):
    d, node, _, col_set, _ = setup
    node_set = node
    node_set.columns = [col_set]
    with pytest.raises(Exception) as excinfo:
        d.alter_column_default(node_set, col_set)
    assert _is_unsupported_operation(excinfo.value), repr(excinfo.value)
    assert isinstance(excinfo.value, ValueError)