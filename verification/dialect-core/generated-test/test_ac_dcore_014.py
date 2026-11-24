# hotdocs-criterion: sha256:1ffb1762dc2f7bd50c7860b4d243e3efb491996b3b3992ef946a1b25b9c9626f
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _angle_class():
    base_cls = dialect_core.BaseDialect

    def string_literal(self, v):
        return "<" + v + ">"

    return type("Angle", (base_cls,), {"string_literal": string_literal})


def _node():
    mt = _manifest_types()
    col = mt.Column(name="status", type="string", accepted_values=["new", "it's"])
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders",
        columns=[col],
        original_file_path="models/orders.yml",
    )


def _check_summary(checks):
    return [
        (field(c, "name"), field(c, "expression"), field(c, "enforcement"))
        for c in checks
    ]


def test_base_dialect_string_literal_hook():
    o = _node()
    base = dialect_core.BaseDialect()
    assert base.string_literal("it's") == "'it''s'"
    assert list(base.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    checks = list(base.accepted_value_checks(o))
    assert _check_summary(checks) == [
        ("ck_orders_status_values", "status IN ('new', 'it''s')", "auto")
    ]


def test_angle_dialect_string_literal_hook():
    o = _node()
    Angle = _angle_class()
    angle = Angle()
    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    checks = list(angle.accepted_value_checks(o))
    assert _check_summary(checks) == [
        ("ck_orders_status_values", "status IN (<new>, <it's>)", "auto")
    ]


def test_module_function_with_angle_literal_matches_angle():
    o = _node()
    Angle = _angle_class()
    angle = Angle()
    via_module = list(dialect_core.accepted_value_checks(o, literal=Angle().string_literal))
    via_angle = list(angle.accepted_value_checks(o))
    assert _check_summary(via_module) == _check_summary(via_angle)
    assert _check_summary(via_module) == [
        ("ck_orders_status_values", "status IN (<new>, <it's>)", "auto")
    ]