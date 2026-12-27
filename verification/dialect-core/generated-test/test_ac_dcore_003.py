# hotdocs-criterion: sha256:20a4dc3f1521e73c6f4e62f5a0512aa8ca24542e3d0fbf37aed6cd4e470b2799
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _manifest_types():
    gen = _gen_dir()
    assert gen is not None, "no gen directory above dialect_core"
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    assert path.is_file(), "manifest-types not found under gen"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _orders_node():
    mt = _manifest_types()
    columns = [
        mt.Column(name="status", type="string", accepted_values=["new", "it's"]),
        mt.Column(name="qty", type="float64", accepted_values=[1, 2.5]),
        mt.Column(name="flag", type="boolean", accepted_values=[True]),
        mt.Column(name="note", type="string", accepted_values=None),
    ]
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=columns,
        original_file_path="models/orders.yml",
    )


def test_ac_dcore_003_accepted_value_checks():
    node = _orders_node()
    checks = dialect_core.accepted_value_checks(node)
    checks = list(checks)

    got = [
        (field(c, "name"), field(c, "expression"), field(c, "enforcement"))
        for c in checks
    ]
    assert got == [
        ("ck_orders_status_values", "status IN ('new', 'it''s')", "auto"),
        ("ck_orders_qty_values", "qty IN (1, 2.5)", "auto"),
        ("ck_orders_flag_values", "flag IN (TRUE)", "auto"),
    ]