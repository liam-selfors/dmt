# hotdocs-criterion: sha256:5230921598f1803d26f2b5772a458d58b8b20a6ec438d16597a1e3c9491c1029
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
    here = Path(dialect_core.__file__).resolve()
    gen = None
    for p in here.parents:
        if p.name == "gen":
            gen = p
            break
    candidates = []
    if gen is not None:
        base = gen / "manifest-types"
        candidates.append(base / "manifest_types.py")
        candidates.append(base / "manifest_types" / "__init__.py")
    path = None
    for c in candidates:
        if c.is_file():
            path = c
            break
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    assert path is not None, "manifest-types module not found"
    return load_module(str(path), "manifest_types")


def _make_angle():
    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    return Angle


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


def test_ac_dcore_014_string_literal_hook_overrides_every_renderer():
    Angle = _make_angle()
    o = _node()
    base = dialect_core.BaseDialect()
    angle = Angle()

    # BaseDialect
    assert base.string_literal("it's") == "'it''s'"
    assert list(base.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    _assert_single_check(base.accepted_value_checks(o), "status IN ('new', 'it''s')")

    # Angle
    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    angle_checks = list(angle.accepted_value_checks(o))
    _assert_single_check(angle_checks, "status IN (<new>, <it's>)")

    # Module function with literal=Angle().string_literal
    module_checks = list(
        dialect_core.accepted_value_checks(o, literal=Angle().string_literal)
    )
    _assert_single_check(module_checks, "status IN (<new>, <it's>)")
    assert len(angle_checks) == len(module_checks)
    for a, m in zip(angle_checks, module_checks):
        for name in ("name", "expression", "enforcement"):
            assert field(a, name) == field(m, name)