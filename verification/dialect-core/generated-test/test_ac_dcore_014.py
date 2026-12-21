# hotdocs-criterion: sha256:3558d02228eb8dddfd32991f33021af650ddd25a26a154a661709cc9637757ea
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


def _find_dep_path(slug, module_name):
    here = Path(dialect_core.__file__).resolve()
    candidates = []
    for p in here.parents:
        if p.name == "gen":
            candidates.append(p / slug)
        candidates.append(p / "gen" / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    path = _find_dep_path("manifest-types", "manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None or (
            existing_file
            and os.path.realpath(existing_file) == os.path.realpath(str(path))
        ):
            return existing
    assert path is not None, "manifest-types module not found"
    return load_module(str(path), "manifest_types")


def _make_angle():
    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    return Angle


def _orders_node():
    mt = _manifest_types()
    column = mt.Column(name="status", type="string", accepted_values=["new", "it's"])
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders",
        columns=[column],
    )


def _assert_single_check(checks, expression):
    checks = list(checks)
    assert len(checks) == 1
    ck = checks[0]
    assert field(ck, "name") == "ck_orders_status_values"
    assert field(ck, "expression") == expression
    assert field(ck, "enforcement") == "auto"


def test_ac_dcore_014_base_dialect():
    o = _orders_node()
    d = dialect_core.BaseDialect()
    assert d.string_literal("it's") == "'it''s'"
    assert list(d.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    _assert_single_check(d.accepted_value_checks(o), "status IN ('new', 'it''s')")


def test_ac_dcore_014_angle_dialect():
    Angle = _make_angle()
    o = _orders_node()
    a = Angle()
    assert a.string_literal("it's") == "<it's>"
    assert list(a.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    _assert_single_check(a.accepted_value_checks(o), "status IN (<new>, <it's>)")


def test_ac_dcore_014_module_function_with_angle_literal():
    Angle = _make_angle()
    o = _orders_node()
    via_module = list(dialect_core.accepted_value_checks(o, literal=Angle().string_literal))
    via_method = list(Angle().accepted_value_checks(o))
    _assert_single_check(via_module, "status IN (<new>, <it's>)")
    assert len(via_module) == len(via_method) == 1
    for name in ("name", "expression", "enforcement"):
        assert field(via_module[0], name) == field(via_method[0], name)