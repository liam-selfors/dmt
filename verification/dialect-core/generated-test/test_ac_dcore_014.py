# hotdocs-criterion: sha256:b036adbc20274308d47c3515673face9342d21ae4ef5c4fa7f7624cc132ae581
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


def _candidate_paths():
    roots = []
    try:
        for p in Path(dialect_core.__file__).resolve().parents:
            if p.name == "gen":
                roots.append(p)
                break
    except Exception:
        pass
    for p in [Path.cwd().resolve()] + list(Path.cwd().resolve().parents):
        g = p / "gen"
        if g.is_dir():
            roots.append(g)
            break
    out = []
    for gen in roots:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        return existing
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None) or ""
        if f and os.path.basename(os.path.dirname(f)) in ("manifest-types", "manifest_types"):
            if hasattr(mod, "Node") and hasattr(mod, "Column"):
                return mod
    paths = _candidate_paths()
    assert paths, "manifest-types module not found"
    return load_module(str(paths[0]), "manifest_types")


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


def _check_tuple(c):
    return (field(c, "name"), field(c, "expression"), field(c, "enforcement"))


def test_ac_dcore_014_string_literal_hook_flows_everywhere():
    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    o = _node()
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