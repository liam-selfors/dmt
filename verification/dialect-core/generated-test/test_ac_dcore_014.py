# hotdocs-criterion: sha256:961417084216360f582f2eab68110774e5098f2b832e44fe2a2945b46d1d8d23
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


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    repo_root = gen.parent
    base = repo_root / "gen" / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node():
    mt = _manifest_types()
    col = mt.Column(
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
        description="Orders",
        columns=[col],
        original_file_path="models/orders.yml",
    )


def _angle_class():
    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    return Angle


def _assert_single_check(checks, name, expression):
    checks = list(checks)
    assert len(checks) == 1, checks
    ck = checks[0]
    assert field(ck, "name") == name
    assert field(ck, "expression") == expression
    assert field(ck, "enforcement") == "auto"


def test_base_dialect_string_literal_comment_and_checks():
    o = _node()
    d = dialect_core.BaseDialect()
    assert d.string_literal("it's") == "'it''s'"
    assert list(d.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    _assert_single_check(
        d.accepted_value_checks(o),
        "ck_orders_status_values",
        "status IN ('new', 'it''s')",
    )


def test_angle_override_flows_through_renderers():
    o = _node()
    a = _angle_class()()
    assert a.string_literal("it's") == "<it's>"
    assert list(a.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    _assert_single_check(
        a.accepted_value_checks(o),
        "ck_orders_status_values",
        "status IN (<new>, <it's>)",
    )


def test_module_function_with_angle_literal_matches_angle():
    o = _node()
    Angle = _angle_class()
    via_module = list(dialect_core.accepted_value_checks(o, literal=Angle().string_literal))
    _assert_single_check(
        via_module,
        "ck_orders_status_values",
        "status IN (<new>, <it's>)",
    )
    via_method = list(Angle().accepted_value_checks(o))
    assert [
        (field(c, "name"), field(c, "expression"), field(c, "enforcement"))
        for c in via_module
    ] == [
        (field(c, "name"), field(c, "expression"), field(c, "enforcement"))
        for c in via_method
    ]