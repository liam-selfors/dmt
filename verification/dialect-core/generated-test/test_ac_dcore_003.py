# hotdocs-criterion: sha256:1856d921213dc5ea1c7a005f8fb90c5d0cad983155bbe343e94f4b2e17d0ea9b
"""AC-DCORE-003: accepted_value_checks renders one Check per column with accepted values."""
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


def _manifest_types():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file:
        try:
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _orders_node():
    mt = _manifest_types()
    columns = [
        mt.Column(name="status", type="string", accepted_values=["new", "it's"]),
        mt.Column(name="qty", type="float64", accepted_values=[1, 2.5]),
        mt.Column(name="flag", type="boolean", accepted_values=[True]),
        mt.Column(name="note", type="string", accepted_values=None),
    ]
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=columns,
        original_file_path="models/orders.yml",
    )


def test_ac_dcore_003_accepted_value_checks():
    node = _orders_node()

    checks = dialect_core.accepted_value_checks(node)

    assert isinstance(checks, list)
    assert len(checks) == 3

    names = [field(c, "name") for c in checks]
    assert names == [
        "ck_orders_status_values",
        "ck_orders_qty_values",
        "ck_orders_flag_values",
    ]

    expressions = [field(c, "expression") for c in checks]
    assert expressions == [
        "status IN ('new', 'it''s')",
        "qty IN (1, 2.5)",
        "flag IN (TRUE)",
    ]

    for check in checks:
        assert field(check, "enforcement") == "auto"

    assert "ck_orders_note_values" not in names