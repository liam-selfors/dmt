# hotdocs-criterion: sha256:3337624e0d35f785a8145318f614304267efad1992a76137a4983981c4c39a6e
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


def _manifest_types():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _build_node():
    mt = _manifest_types()
    column = mt.Column(name="amount", type="bigint")
    check = mt.Check(name="ck_t_amount", expression="amount >= 0")
    pk = mt.KeyConstraint(name="pk_t", columns=["amount"])
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[column],
        primary_key=pk,
        checks=[check],
        original_file_path="models/t.yml",
    )
    return node, check, pk


def test_ac_dcore_015_add_constraint_warning_returns_none():
    dialect = dialect_core.BaseDialect()
    node, check, pk = _build_node()

    check_result = dialect.add_constraint_warning(node, "check", check, "native")
    pk_result = dialect.add_constraint_warning(
        node, "primary_key", pk, "informational"
    )

    assert check_result is None
    assert pk_result is None