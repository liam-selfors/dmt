# hotdocs-criterion: sha256:a8e75d99614f89c229e55b3ab66ab35e079a803b65bce73f5b649a112a7dd54f
"""AC-DCORE-015: BaseDialect.add_constraint_warning returns None.

Given BaseDialect() and node core.t with column amount bigint, check
ck_t_amount "amount >= 0" and primary key pk_t [amount]
When add_constraint_warning is called with (t, "check", ck_t_amount, "native")
and (t, "primary_key", pk_t, "informational")
Then both return None
"""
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


def _manifest_types():
    """Load manifest-types the way the component does: by file path from gen/."""
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    if (base / "manifest_types.py").is_file():
        path = base / "manifest_types.py"
    else:
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    existing_file = getattr(existing, "__file__", None)
    if existing is not None and existing_file:
        try:
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _build_node():
    mt = _manifest_types()
    column = mt.Column(name="amount", type="bigint", nullable=False)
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


def test_ac_dcore_015_add_constraint_warning_returns_none():
    dialect = dialect_core.BaseDialect()
    node, check, pk = _build_node()

    check_result = dialect.add_constraint_warning(node, "check", check, "native")
    pk_result = dialect.add_constraint_warning(
        node, "primary_key", pk, "informational"
    )

    assert check_result is None
    assert pk_result is None