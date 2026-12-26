# hotdocs-criterion: sha256:9cf3c5dacc74f52b17f9046dbab6518d66eb7e53b2e6d5438a852e25cb9cbcbe
"""AC-DCORE-014: string_literal is the single hook every string value goes
through (comments and accepted-value checks), and the module function
accepted_value_checks accepts the hook as its `literal` argument."""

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
    here = Path(dialect_core.__file__).resolve()
    gen = None
    for p in here.parents:
        if p.name == "gen":
            gen = p
            break
    candidates = []
    if gen is not None:
        candidates.append(gen / "manifest-types")
        tool_root = gen.parent
        candidates.append(tool_root / "gen" / "manifest-types")
    path = None
    for base in candidates:
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    existing = sys.modules.get("manifest_types")
    if path is None:
        assert existing is not None, "manifest-types module not found"
        return existing
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), "manifest_types")


def _node():
    mt = _manifest_types()
    column = mt.Column(
        name="status",
        type="string",
        accepted_values=["new", "it's"],
    )
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders",
        columns=[column],
        original_file_path="models/orders.yml",
    )


def _angle_class():
    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    return Angle


def _assert_single_check(checks, expression):
    checks = list(checks)
    assert len(checks) == 1, checks
    check = checks[0]
    assert field(check, "name") == "ck_orders_status_values"
    assert field(check, "expression") == expression
    assert field(check, "enforcement") == "auto"
    return check


def test_base_dialect_uses_sql_string():
    o = _node()
    base = dialect_core.BaseDialect()
    assert base.string_literal("it's") == "'it''s'"
    assert list(base.comment_table(o)) == [
        "COMMENT ON TABLE core.orders IS 'Orders'"
    ]
    _assert_single_check(
        base.accepted_value_checks(o), "status IN ('new', 'it''s')"
    )


def test_angle_override_flows_through_every_renderer():
    o = _node()
    Angle = _angle_class()
    angle = Angle()
    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(o)) == [
        "COMMENT ON TABLE core.orders IS <Orders>"
    ]
    _assert_single_check(
        angle.accepted_value_checks(o), "status IN (<new>, <it's>)"
    )


def test_module_function_with_angle_literal_matches_angle_method():
    o = _node()
    Angle = _angle_class()
    angle = Angle()
    from_method = _assert_single_check(
        angle.accepted_value_checks(o), "status IN (<new>, <it's>)"
    )
    from_module = _assert_single_check(
        dialect_core.accepted_value_checks(o, literal=Angle().string_literal),
        "status IN (<new>, <it's>)",
    )
    for name in ("name", "expression", "enforcement"):
        assert field(from_module, name) == field(from_method, name)