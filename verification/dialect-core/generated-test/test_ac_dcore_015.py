# hotdocs-criterion: sha256:a751d6ee970583e780fba5dacddeb6547ef34b228d8071b16e2ce9cad31d7692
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build():
    mt = _manifest_types()
    column = mt.Column(name="amount", type="bigint")
    check = mt.Check(name="ck_t_amount", expression="amount >= 0")
    pk = mt.KeyConstraint(name="pk_t", columns=["amount"])
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[column],
        primary_key=pk,
        checks=[check],
        original_file_path="models/t.yml",
    )
    return node, check, pk


def test_ac_dcore_015_base_add_constraint_warning_returns_none():
    dialect = dialect_core.BaseDialect()
    node, check, pk = _build()

    check_result = dialect.add_constraint_warning(node, "check", check, "native")
    pk_result = dialect.add_constraint_warning(
        node, "primary_key", pk, "informational"
    )

    assert check_result is None
    assert pk_result is None