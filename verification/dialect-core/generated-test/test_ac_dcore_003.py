# hotdocs-criterion: sha256:d152071cae9e9ce6d372a3204186c59758dbf71bfc95dfdcca48b1ecbb4bbab2
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    try:
        gen = next(
            p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
        )
    except StopIteration:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    if flat.is_file():
        return load_module(flat, "manifest_types")
    if pkg.is_file():
        return load_module(pkg, "manifest_types")
    return None


def _column(mt, name, type_text, accepted_values):
    kwargs = dict(
        name=name,
        type=type_text,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=accepted_values,
        meta={},
        renamed_from=None,
    )
    if mt is not None and hasattr(mt, "Column"):
        return mt.Column(**kwargs)
    return SimpleNamespace(**kwargs)


def _node(mt, columns):
    kwargs = dict(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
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
    if mt is not None and hasattr(mt, "Node"):
        return mt.Node(**kwargs)
    return SimpleNamespace(**kwargs)


def test_accepted_value_checks_renders_values_per_column_in_order():
    mt = _load_manifest_types()
    columns = [
        _column(mt, "status", "string", ["new", "it's"]),
        _column(mt, "qty", "decimal(10,2)", [1, 2.5]),
        _column(mt, "flag", "boolean", [True]),
        _column(mt, "note", "string", None),
    ]
    node = _node(mt, columns)

    checks = dialect_core.accepted_value_checks(node)

    assert isinstance(checks, list)
    got = [
        (field(c, "name"), field(c, "expression"), field(c, "enforcement"))
        for c in checks
    ]
    assert got == [
        ("ck_orders_status_values", "status IN ('new', 'it''s')", "auto"),
        ("ck_orders_qty_values", "qty IN (1, 2.5)", "auto"),
        ("ck_orders_flag_values", "flag IN (TRUE)", "auto"),
    ]