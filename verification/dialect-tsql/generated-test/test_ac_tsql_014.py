# hotdocs-criterion: sha256:6ae1eaca4487cc7418e66ebb58171db86d4db97d98db0c6e3aed4470cabd2071
"""AC-TSQL-014: sqlserver alter_column_default drops and/or adds the named default constraint."""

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


def _manifest_types():
    gen = next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(mt, default):
    return mt.Column(
        name="status",
        type="string(10)",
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


def _orders(mt, column):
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


def test_ac_tsql_014_alter_column_default():
    mt = _manifest_types()
    s = dialect_tsql.dialect("sqlserver")

    st = _column(mt, "'new'")
    st0 = _column(mt, None)
    st2 = _column(mt, "'old'")
    o = _orders(mt, st)

    first = s.alter_column_default(o, st0, old=st)
    second = s.alter_column_default(o, st, old=st0)
    third = s.alter_column_default(o, st, old=st2)

    assert list(first) == ["ALTER TABLE core.orders DROP CONSTRAINT df_orders_status"]
    assert list(second) == [
        "ALTER TABLE core.orders ADD CONSTRAINT df_orders_status DEFAULT 'new' FOR status"
    ]
    assert list(third) == [
        "ALTER TABLE core.orders DROP CONSTRAINT df_orders_status",
        "ALTER TABLE core.orders ADD CONSTRAINT df_orders_status DEFAULT 'new' FOR status",
    ]