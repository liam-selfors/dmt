# hotdocs-criterion: sha256:99def3e4fe0d84c371110eb68970de1feae39842b12d0e52128495d0ef6a19ca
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
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(mt, name, type_, accepted_values):
    return mt.Column(
        name=name,
        type=type_,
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


def _node(mt):
    return mt.Node(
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
        columns=[
            _column(mt, "status", "string", ["new", "it's"]),
            _column(mt, "qty", "float64", [1, 2.5]),
            _column(mt, "flag", "boolean", [True]),
            _column(mt, "note", "string", None),
        ],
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


def test_ac_dcore_003_accepted_value_checks():
    mt = _manifest_types()
    node = _node(mt)

    checks = dialect_core.accepted_value_checks(node)

    got = [
        (field(c, "name"), field(c, "expression"), field(c, "enforcement"))
        for c in checks
    ]
    assert got == [
        ("ck_orders_status_values", "status IN ('new', 'it''s')", "auto"),
        ("ck_orders_qty_values", "qty IN (1, 2.5)", "auto"),
        ("ck_orders_flag_values", "flag IN (TRUE)", "auto"),
    ]