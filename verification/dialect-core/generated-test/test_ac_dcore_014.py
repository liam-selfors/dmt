# hotdocs-criterion: sha256:5a993c55c01509da63df77c8acb799f3b511407a1d736ff83188c3f90b2b83bd
import importlib.util
import os
import sys
from pathlib import Path


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dialect_core():
    import dialect_core

    return dialect_core


def _manifest_types(dialect_core):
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
    existing = sys.modules.get("manifest_types")
    for path in candidates:
        if path.is_file():
            path = path.resolve()
            if existing is not None:
                existing_file = getattr(existing, "__file__", None)
                if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                    return existing
            return load_module(str(path), "manifest_types")
    if existing is not None:
        return existing
    raise AssertionError("manifest-types module not found")


def _node(mt):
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


def _check_tuple(check):
    return (
        field(check, "name"),
        field(check, "expression"),
        field(check, "enforcement"),
    )


def test_ac_dcore_014_string_literal_hook_is_used_everywhere():
    dialect_core = _dialect_core()
    mt = _manifest_types(dialect_core)

    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    o = _node(mt)
    base = dialect_core.BaseDialect()
    angle = Angle()

    # BaseDialect
    assert base.string_literal("it's") == "'it''s'"
    assert list(base.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    base_checks = list(base.accepted_value_checks(o))
    assert len(base_checks) == 1
    assert _check_tuple(base_checks[0]) == (
        "ck_orders_status_values",
        "status IN ('new', 'it''s')",
        "auto",
    )

    # Angle
    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    angle_checks = list(angle.accepted_value_checks(o))
    assert len(angle_checks) == 1
    assert _check_tuple(angle_checks[0]) == (
        "ck_orders_status_values",
        "status IN (<new>, <it's>)",
        "auto",
    )

    # Module function with literal=Angle().string_literal
    module_checks = list(dialect_core.accepted_value_checks(o, literal=Angle().string_literal))
    assert len(module_checks) == 1
    assert _check_tuple(module_checks[0]) == _check_tuple(angle_checks[0])