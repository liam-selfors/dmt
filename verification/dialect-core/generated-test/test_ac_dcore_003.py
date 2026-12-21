# hotdocs-criterion: sha256:4e8f277aabe62895e6fe2e610d5aa3b046bf380aadce62e1694797b6148a4511
"""AC-DCORE-003: accepted_value_checks renders one check per column with
non-null accepted_values, in column order, with strings through sql_string,
ints with str, floats with repr and booleans as TRUE/FALSE."""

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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    candidates = []
    repo_root = Path(os.getcwd())
    candidates.append(repo_root / "gen" / slug)
    candidates.append(gen / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise FileNotFoundError("dependency " + slug + " not found")


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    # Prefer whichever copy dialect_core itself already loaded, so classes match.
    for mod in list(sys.modules.values()):
        mod_file = getattr(mod, "__file__", None)
        if mod_file and Path(mod_file).name == path.name and Path(mod_file).resolve() == path.resolve():
            return mod
    return load_module(str(path), module_name)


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
    mt = _manifest_types()
    node = _orders_node(mt)

    checks = dialect_core.accepted_value_checks(node)
    checks = list(checks)

    got = [
        (field(c, "name"), field(c, "expression"), field(c, "enforcement"))
        for c in checks
    ]
    assert got == [
        ("ck_orders_status_values", "status IN ('new', 'it''s')", "auto"),
        ("ck_orders_qty_values", "qty IN (1, 2.5)", "auto"),
        ("ck_orders_flag_values", "flag IN (TRUE)", "auto"),
    ]