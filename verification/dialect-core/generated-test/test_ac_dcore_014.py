# hotdocs-criterion: sha256:ddaec01fdff5ce68405a2b5104608d6d8394193684b6c0cfeae68b064f10eec3
"""AC-DCORE-014: string_literal is the single hook for string values in
comment_table and accepted_value_checks (R-DCORE-003)."""

import importlib.util
import os
import sys
import types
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
    # Prefer the very module dialect_core itself loaded, so classes are shared.
    for value in list(vars(dialect_core).values()):
        if (
            isinstance(value, types.ModuleType)
            and hasattr(value, "Node")
            and hasattr(value, "Column")
            and hasattr(value, "Check")
        ):
            return value
    candidates = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p)
                break
    except Exception:
        pass
    candidates.append(Path(os.getcwd()) / "gen")
    for gen in candidates:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
        if not path.is_file():
            continue
        existing = sys.modules.get("manifest_types")
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(
                str(path)
            ):
                return existing
        return load_module(str(path), "manifest_types")
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node"):
        return existing
    raise RuntimeError("manifest-types module not found")


def _angle_class():
    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    return Angle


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
        database=None,
        schema="core",
        source_name=None,
        description="Orders",
        columns=[column],
        original_file_path="models/orders.yml",
    )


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
    d = dialect_core.BaseDialect()
    assert d.string_literal("it's") == "'it''s'"
    assert list(d.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    _assert_single_check(d.accepted_value_checks(o), "status IN ('new', 'it''s')")


def test_angle_override_reaches_every_renderer():
    o = _node()
    a = _angle_class()()
    assert a.string_literal("it's") == "<it's>"
    assert list(a.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    _assert_single_check(a.accepted_value_checks(o), "status IN (<new>, <it's>)")


def test_module_function_with_angle_literal_matches_angle():
    o = _node()
    Angle = _angle_class()
    angle_check = _assert_single_check(
        Angle().accepted_value_checks(o), "status IN (<new>, <it's>)"
    )
    module_checks = dialect_core.accepted_value_checks(
        o, literal=Angle().string_literal
    )
    module_check = _assert_single_check(module_checks, "status IN (<new>, <it's>)")
    for name in ("name", "expression", "enforcement"):
        assert field(module_check, name) == field(angle_check, name)