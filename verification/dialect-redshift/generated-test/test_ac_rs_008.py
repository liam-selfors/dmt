# hotdocs-criterion: sha256:2742e6116c165f9203f030b0e9c0dfa33e953d1967fc7f5186d6833b3fbef739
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


def _gen_dir():
    return next(
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
    )


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _is_unsupported(exc):
    return any(c.__name__ == "UnsupportedOperation" for c in type(exc).__mro__)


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


def _node(mt, columns):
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


@pytest.fixture
def setup():
    d = dialect_redshift.dialect()
    mt = load_dep("manifest-types")
    return d, mt


def test_string_to_string_with_bigint_old_raises(setup):
    d, mt = setup
    new = _column(mt, "note", "string(40)")
    old = _column(mt, "note", "bigint")
    o = _node(mt, [new])
    with pytest.raises(ValueError) as info:
        d.alter_column_type(o, new, old=old)
    assert _is_unsupported(info.value)


def test_bigint_with_string_old_raises(setup):
    d, mt = setup
    new = _column(mt, "note", "bigint")
    old = _column(mt, "note", "string(20)")
    o = _node(mt, [new])
    with pytest.raises(ValueError) as info:
        d.alter_column_type(o, new, old=old)
    assert _is_unsupported(info.value)


def test_no_old_column_raises(setup):
    d, mt = setup
    new = _column(mt, "note", "string(40)")
    o = _node(mt, [new])
    with pytest.raises(ValueError) as info:
        d.alter_column_type(o, new)
    assert _is_unsupported(info.value)