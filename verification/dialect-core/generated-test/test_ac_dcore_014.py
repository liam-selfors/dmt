# hotdocs-criterion: sha256:63fb9b8fb8ab319da8be91f76bd5f33ec853dd53c4bb5979a9a51fd84c5a75a0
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
    own = getattr(dialect_core, "manifest_types", None)
    if own is not None and hasattr(own, "Node") and hasattr(own, "Column"):
        return own
    gen = None
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            gen = p
            break
    assert gen is not None, "no gen directory above dialect_core"
    base = gen / "manifest-types"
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
        columns=[col],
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


def _assert_single_check(checks, expression):
    checks = list(checks)
    assert len(checks) == 1
    ck = checks[0]
    assert field(ck, "name") == "ck_orders_status_values"
    assert field(ck, "expression") == expression
    assert field(ck, "enforcement") == "auto"


def _make_angle_class():
    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    return Angle


def test_ac_dcore_014_string_literal_hook_flows_through_renderers():
    Angle = _make_angle_class()
    o = _node()
    base = dialect_core.BaseDialect()
    angle = Angle()

    assert base.string_literal("it's") == "'it''s'"
    assert list(base.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    _assert_single_check(base.accepted_value_checks(o), "status IN ('new', 'it''s')")

    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    _assert_single_check(angle.accepted_value_checks(o), "status IN (<new>, <it's>)")

    module_checks = list(dialect_core.accepted_value_checks(o, literal=Angle().string_literal))
    _assert_single_check(module_checks, "status IN (<new>, <it's>)")
    angle_checks = list(angle.accepted_value_checks(o))
    for name in ("name", "expression", "enforcement"):
        assert field(module_checks[0], name) == field(angle_checks[0], name)