# hotdocs-criterion: sha256:a5b3124a55250df87f05c664389de72487fa24c10191308f1be51628ca390552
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
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _fixture():
    mt = _manifest_types()
    st = mt.Column(name="status", type="string(10)", default="'new'")
    st0 = mt.Column(name="status", type="string(10)", default=None)
    st2 = mt.Column(name="status", type="string(10)", default="'old'")
    o = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[st],
        original_file_path="models/orders.yml",
    )
    return o, st, st0, st2


def test_ac_tsql_014_alter_column_default_drop_add_constraint():
    s = dialect_tsql.dialect("sqlserver")
    o, st, st0, st2 = _fixture()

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