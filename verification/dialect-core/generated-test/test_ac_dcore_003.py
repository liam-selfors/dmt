# hotdocs-criterion: sha256:5e27d763ea51f6a32c253f325fdfa01ca321dfe2658dee03cb345ec5ec67f6fd
import importlib.util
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


def _load_manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(mt, name, type_text, accepted_values):
    return mt.Column(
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


def _orders_node(mt):
    columns = [
        _column(mt, "status", "string", ["new", "it's"]),
        _column(mt, "qty", "float64", [1, 2.5]),
        _column(mt, "flag", "boolean", [True]),
        _column(mt, "note", "string", None),
    ]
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


def test_ac_dcore_003_accepted_value_checks():
    mt = _load_manifest_types()
    node = _orders_node(mt)

    checks = dialect_core.accepted_value_checks(node)
    checks = list(checks)

    expected = [
        ("ck_orders_status_values", "status IN ('new', 'it''s')"),
        ("ck_orders_qty_values", "qty IN (1, 2.5)"),
        ("ck_orders_flag_values", "flag IN (TRUE)"),
    ]

    assert len(checks) == len(expected), checks
    for check, (name, expression) in zip(checks, expected):
        assert field(check, "name") == name
        assert field(check, "expression") == expression
        assert field(check, "enforcement") == "auto"