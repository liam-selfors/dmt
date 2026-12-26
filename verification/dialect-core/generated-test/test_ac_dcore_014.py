# hotdocs-criterion: sha256:4c8f994e014dde3527fa59a0190f0daca5a9814d1b07a121d3cd11b5e444726c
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


def _manifest_types(dialect_core):
    own = getattr(dialect_core, "manifest_types", None)
    if own is not None and hasattr(own, "Node") and hasattr(own, "Column"):
        return own
    candidates = []
    here = Path(dialect_core.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            candidates.append(p / "manifest-types")
            break
    for p in here.parents:
        candidates.append(p / "gen" / "manifest-types")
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
    assert path is not None, "manifest-types not found"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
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


def _check_tuple(c):
    return (field(c, "name"), field(c, "expression"), field(c, "enforcement"))


def test_ac_dcore_014_string_literal_hook_drives_renderers():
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
    base_checks = list(base.accepted_value_checks(o))
    assert len(base_checks) == 1
    assert _check_tuple(base_checks[0]) == (
        "ck_orders_status_values",
        "status IN ('new', 'it''s')",
        "auto",
    )

    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(o)) == ["COMMENT ON TABLE core.orders IS <Orders>"]
    angle_checks = list(angle.accepted_value_checks(o))
    assert len(angle_checks) == 1
    assert _check_tuple(angle_checks[0]) == (
        "ck_orders_status_values",
        "status IN (<new>, <it's>)",
        "auto",
    )

    module_checks = list(
        dialect_core.accepted_value_checks(o, literal=Angle().string_literal)
    )
    assert len(module_checks) == 1
    assert _check_tuple(module_checks[0]) == _check_tuple(angle_checks[0])