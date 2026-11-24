# hotdocs-criterion: sha256:1ff08f94fecc27cf67f94d1fa65bcaf98d8df4a4bab0fc2e88458ff87608b965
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
    return next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "manifest_types")


def _build_node():
    mt = _manifest_types()
    columns = [
        mt.Column(name="status", type="string", accepted_values=["new", "it's"]),
        mt.Column(name="qty", type="decimal(10,2)", accepted_values=[1, 2.5]),
        mt.Column(name="flag", type="boolean", accepted_values=[True]),
        mt.Column(name="note", type="string", accepted_values=None),
    ]
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=columns,
        original_file_path="models/orders.yml",
    )


def test_ac_dcore_003_accepted_value_checks():
    node = _build_node()
    checks = dialect_core.accepted_value_checks(node)
    checks = list(checks)
    assert len(checks) == 3

    expected = [
        ("ck_orders_status_values", "status IN ('new', 'it''s')"),
        ("ck_orders_qty_values", "qty IN (1, 2.5)"),
        ("ck_orders_flag_values", "flag IN (TRUE)"),
    ]
    for check, (name, expression) in zip(checks, expected):
        assert field(check, "name") == name
        assert field(check, "expression") == expression
        assert field(check, "enforcement") == "auto"

    names = [field(c, "name") for c in checks]
    assert "ck_orders_note_values" not in names