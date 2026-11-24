# hotdocs-criterion: sha256:06066111be4ca5428797c6a34696de5f718c30b138f6ea0860b1253c8261e691
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_redshift


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(mt, name, type_text):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _orders_node(mt, columns):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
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


def _assert_unsupported(excinfo):
    names = [cls.__name__ for cls in type(excinfo.value).__mro__]
    assert "UnsupportedOperation" in names, names


@pytest.fixture
def setup():
    d = dialect_redshift.dialect()
    # Ensure manifest-types is loaded the same way the dialect would load it.
    mt = _load_dep("manifest-types")
    return d, mt


def test_alter_column_type_new_varchar_old_bigint_raises(setup):
    d, mt = setup
    new_col = _column(mt, "note", "string(40)")
    old_col = _column(mt, "note", "bigint")
    o = _orders_node(mt, [new_col])
    with pytest.raises(ValueError) as excinfo:
        d.alter_column_type(o, new_col, old=old_col)
    _assert_unsupported(excinfo)


def test_alter_column_type_new_bigint_old_varchar_raises(setup):
    d, mt = setup
    new_col = _column(mt, "note", "bigint")
    old_col = _column(mt, "note", "string(20)")
    o = _orders_node(mt, [new_col])
    with pytest.raises(ValueError) as excinfo:
        d.alter_column_type(o, new_col, old=old_col)
    _assert_unsupported(excinfo)


def test_alter_column_type_no_old_column_raises(setup):
    d, mt = setup
    new_col = _column(mt, "note", "string(40)")
    o = _orders_node(mt, [new_col])
    with pytest.raises(ValueError) as excinfo:
        d.alter_column_type(o, new_col)
    _assert_unsupported(excinfo)


def test_alter_column_type_explicit_old_none_raises(setup):
    d, mt = setup
    new_col = _column(mt, "note", "string(40)")
    o = _orders_node(mt, [new_col])
    with pytest.raises(ValueError) as excinfo:
        d.alter_column_type(o, new_col, old=None)
    _assert_unsupported(excinfo)