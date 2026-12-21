# hotdocs-criterion: sha256:f57cb88ab502e9de3dbd3b91e55e4c177cd5e017df45a47059096e2d0b2d5031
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _make_node():
    mt = _load_dependency("manifest-types")
    column = mt.Column(
        name="status",
        type="string",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=["new", "it's"],
        meta={},
        renamed_from=None,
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


def test_base_dialect_literal_comment_and_checks():
    o = _make_node()
    base = dialect_core.BaseDialect()
    assert base.string_literal("it's") == "'it''s'"
    assert list(base.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    _assert_single_check(base.accepted_value_checks(o), "status IN ('new', 'it''s')")


def test_angle_dialect_overrides_flow_through():
    Angle = _angle_class()
    o = _make_node()
    angle = Angle()
    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    _assert_single_check(angle.accepted_value_checks(o), "status IN (<new>, <it's>)")


def test_module_function_with_angle_literal_matches_angle():
    Angle = _angle_class()
    o = _make_node()
    angle = Angle()
    via_method = list(angle.accepted_value_checks(o))
    via_module = list(dialect_core.accepted_value_checks(o, literal=Angle().string_literal))
    m = _assert_single_check(via_module, "status IN (<new>, <it's>)")
    d = _assert_single_check(via_method, "status IN (<new>, <it's>)")
    for name in ("name", "expression", "enforcement"):
        assert field(m, name) == field(d, name)