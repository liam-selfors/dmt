# hotdocs-criterion: sha256:c4dd6d936c1f2d6964a33e88ba9cc36c3927b884bab364dfb3a5d7a0b35f31ff
"""AC-DCORE-003: accepted_value_checks renders one check per column with accepted values."""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_manifest_types():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    repo_gen = Path.cwd() / "gen"
    candidates = []
    if (repo_gen / "manifest-types").is_dir():
        candidates.append(repo_gen)
    candidates.append(gen)
    for g in candidates:
        path, module_name = _dependency_path(g, "manifest-types")
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        existing_file = getattr(existing, "__file__", None) if existing else None
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
        return load_module(str(path), module_name)
    raise AssertionError("manifest-types module not found")


def _build_node():
    mt = _load_manifest_types()
    columns = [
        mt.Column(name="status", type="string", accepted_values=["new", "it's"]),
        mt.Column(name="qty", type="decimal(10,2)", accepted_values=[1, 2.5]),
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
    node = _build_node()

    checks = dialect_core.accepted_value_checks(node)

    checks = list(checks)
    assert len(checks) == 3

    expected = [
        ("ck_orders_status_values", "status IN ('new', 'it''s')"),
        ("ck_orders_qty_values", "qty IN (1, 2.5)"),
        ("ck_orders_flag_values", "flag IN (TRUE)"),
    ]
    actual = [(field(c, "name"), field(c, "expression")) for c in checks]
    assert actual == expected

    for c in checks:
        assert field(c, "enforcement") == "auto"