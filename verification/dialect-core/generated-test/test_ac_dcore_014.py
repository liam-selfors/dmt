# hotdocs-criterion: sha256:ed00e2ab64b5031e595230a2992f8b6fb0b27e27ad00775eb694946001f4cb7d
import importlib.util
import os
import sys
from pathlib import Path


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types(dialect_core):
    candidates = []
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            base = p / "manifest-types"
            candidates.append(base / "manifest_types.py")
            candidates.append(base / "manifest_types" / "__init__.py")
    path = None
    for c in candidates:
        if c.is_file():
            path = c
            break
    assert path is not None, "manifest-types module not found"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node(mt):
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


def _check_summary(checks):
    return [
        (field(c, "name"), field(c, "expression"), field(c, "enforcement"))
        for c in list(checks)
    ]


def test_ac_dcore_014_string_literal_hook_used_everywhere():
    import dialect_core

    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    mt = _manifest_types(dialect_core)
    o = _node(mt)
    base = dialect_core.BaseDialect()
    angle = Angle()

    assert base.string_literal("it's") == "'it''s'"
    assert list(base.comment_table(o)) == ["COMMENT ON TABLE core.orders IS 'Orders'"]
    assert _check_summary(base.accepted_value_checks(o)) == [
        ("ck_orders_status_values", "status IN ('new', 'it''s')", "auto")
    ]

    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    angle_checks = _check_summary(angle.accepted_value_checks(o))
    assert angle_checks == [
        ("ck_orders_status_values", "status IN (<new>, <it's>)", "auto")
    ]

    module_checks = _check_summary(
        dialect_core.accepted_value_checks(o, literal=Angle().string_literal)
    )
    assert module_checks == angle_checks