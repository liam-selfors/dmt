# hotdocs-criterion: sha256:1ba93e4dbae6bed0942263934797c3fc6d20a6ddb5e943d6e872b203fffdfe20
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
    here = Path(dialect_core.__file__).resolve()
    gen = next((p for p in here.parents if p.name == "gen"), None)
    roots = []
    if gen is not None:
        roots.append(gen.parent / "gen")
        roots.append(gen)
    roots.append(Path.cwd() / "gen")
    path = None
    for root in roots:
        base = root / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            path = flat.resolve()
            break
        if pkg.is_file():
            path = pkg.resolve()
            break
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None and existing_file:
            return existing
        if existing_file and path is not None and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    assert path is not None, "manifest-types not found"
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


def _check_tuple(check):
    return (
        field(check, "name"),
        field(check, "expression"),
        field(check, "enforcement"),
    )


def test_ac_dcore_014_string_literal_hook_flows_through_renderers():
    import dialect_core

    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    mt = _manifest_types(dialect_core)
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
    mod_checks = list(dialect_core.accepted_value_checks(o, literal=Angle().string_literal))
    assert len(mod_checks) == 1
    assert _check_tuple(mod_checks[0]) == _check_tuple(angle_checks[0])