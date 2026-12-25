# hotdocs-criterion: sha256:fb0c78a647dceda8489f83678b6eaf62cb1509cd5f5b91880ee051f4641d8e02
"""AC-DCORE-003: accepted_value_checks renders one check per column with
non-null accepted_values, in column order, with literal/number/boolean
rendering per R-DCORE-003."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    """Load manifest-types the way dependency loading does, reusing an
    already-loaded copy of the same file. Returns None if not found."""
    here = Path(dialect_core.__file__).resolve()
    gen = next((p for p in here.parents if p.name == "gen"), None)
    if gen is None:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _build_node():
    specs = [
        ("status", "string", ["new", "it's"]),
        ("qty", "decimal(10,2)", [1, 2.5]),
        ("flag", "boolean", [True]),
        ("note", "string", None),
    ]
    mt = _manifest_types()
    if mt is not None and hasattr(mt, "Node") and hasattr(mt, "Column"):
        columns = [
            mt.Column(name=n, type=t, accepted_values=av) for n, t, av in specs
        ]
        return mt.Node(
            unique_id="entity.shop.orders",
            resource_type="entity",
            package="shop",
            name="orders",
            database=None,
            schema="core",
            source_name=None,
            columns=columns,
            original_file_path="models/orders.yml",
        )
    columns = [
        SimpleNamespace(
            name=n, type=t, nullable=True, default=None, identity=False,
            description="", classification=None, tags=[], accepted_values=av,
            meta={}, renamed_from=None, default_sql=False, default_printed=None,
        )
        for n, t, av in specs
    ]
    return SimpleNamespace(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", database=None, schema="core", source_name=None,
        description="", subject_area=None, tags=[], owner=None, meta={},
        columns=columns, primary_key=None, unique_keys=[], foreign_keys=[],
        checks=[], indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path="models/orders.yml",
    )


def test_ac_dcore_003_accepted_value_checks():
    node = _build_node()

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