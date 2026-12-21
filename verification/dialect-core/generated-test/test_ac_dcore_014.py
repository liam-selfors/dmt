# hotdocs-criterion: sha256:15fde5b16f9529563b700d59095fcd07f791618164e1d2f47dbbc1ee91d4bc5c
"""AC-DCORE-014: string_literal is the single hook for string values.

Covers R-DCORE-003.
"""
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


def _manifest_types_path():
    here = Path(dialect_core.__file__).resolve()
    candidates = []
    for p in here.parents:
        if p.name == "gen":
            candidates.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir():
            candidates.append(g)
    for gen in candidates:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        if flat.is_file():
            return flat
        pkg = base / "manifest_types" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _manifest_types():
    module_name = "manifest_types"
    # Prefer the copy dialect_core itself already holds, so classes are shared.
    for value in vars(dialect_core).values():
        if (
            getattr(value, "__name__", None) == module_name
            and hasattr(value, "Node")
            and hasattr(value, "Column")
        ):
            return value
    existing = sys.modules.get(module_name)
    path = _manifest_types_path()
    if existing is not None and hasattr(existing, "Node"):
        existing_file = getattr(existing, "__file__", None)
        if path is None or (
            existing_file
            and os.path.realpath(existing_file) == os.path.realpath(str(path))
        ):
            return existing
    assert path is not None, "manifest-types module not found"
    return load_module(str(path), module_name)


def _orders_node():
    mt = _manifest_types()
    status = mt.Column(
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
        columns=[status],
        original_file_path="models/orders.yml",
    )


def _angle_class():
    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    return Angle


def _check_tuple(check):
    return (
        field(check, "name"),
        field(check, "expression"),
        field(check, "enforcement"),
    )


def test_base_dialect_uses_sql_string():
    o = _orders_node()
    d = dialect_core.BaseDialect()

    assert d.string_literal("it's") == "'it''s'"
    assert list(d.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]

    checks = list(d.accepted_value_checks(o))
    assert len(checks) == 1
    assert _check_tuple(checks[0]) == (
        "ck_orders_status_values",
        "status IN ('new', 'it''s')",
        "auto",
    )


def test_angle_dialect_overrides_string_literal_everywhere():
    o = _orders_node()
    a = _angle_class()()

    assert a.string_literal("it's") == "<it's>"
    assert list(a.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]

    checks = list(a.accepted_value_checks(o))
    assert len(checks) == 1
    assert _check_tuple(checks[0]) == (
        "ck_orders_status_values",
        "status IN (<new>, <it's>)",
        "auto",
    )


def test_module_function_with_angle_literal_matches_angle_method():
    o = _orders_node()
    Angle = _angle_class()
    a = Angle()

    via_method = list(a.accepted_value_checks(o))
    via_module = list(
        dialect_core.accepted_value_checks(o, literal=Angle().string_literal)
    )

    assert len(via_module) == 1
    assert _check_tuple(via_module[0]) == (
        "ck_orders_status_values",
        "status IN (<new>, <it's>)",
        "auto",
    )
    assert [_check_tuple(c) for c in via_module] == [
        _check_tuple(c) for c in via_method
    ]