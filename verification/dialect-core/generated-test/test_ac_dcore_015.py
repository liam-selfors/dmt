# hotdocs-criterion: sha256:b9fbd154ddee8e202651e836bee8e0e0e9b488ecc8176e4bf03cf1b49572fe9c
import importlib.util
import os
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


def _manifest_types():
    """Load manifest-types the way dependency loading does, reusing the
    already-loaded copy when it is the same file; None if not found."""
    try:
        here = Path(dialect_core.__file__).resolve()
    except Exception:
        return None
    gen = next((p for p in here.parents if p.name == "gen"), None)
    if gen is None:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return None
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build_node():
    mt = _manifest_types()
    if mt is not None and all(
        hasattr(mt, n) for n in ("Node", "Column", "Check", "KeyConstraint")
    ):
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
        )
        return node, check, pk
    column = SimpleNamespace(
        name="amount", type="bigint", nullable=True, default=None,
        identity=False, description="", classification=None, tags=[],
        accepted_values=None, meta={}, renamed_from=None, default_sql=False,
    )
    check = SimpleNamespace(name="ck_t_amount", expression="amount >= 0",
                            enforcement="auto")
    pk = SimpleNamespace(name="pk_t", columns=["amount"], enforcement="auto")
    node = SimpleNamespace(
        unique_id="entity.shop.t", resource_type="entity", package="shop",
        name="t", database=None, schema="core", source_name=None,
        description="", subject_area=None, tags=[], owner=None, meta={},
        columns=[column], primary_key=pk, unique_keys=[], foreign_keys=[],
        checks=[check], indexes=[], physical={}, grants=[],
        renamed_from=None, original_file_path="models/t.yml",
    )
    return node, check, pk


def test_ac_dcore_015_base_add_constraint_warning_returns_none():
    dialect = dialect_core.BaseDialect()
    node, check, pk = _build_node()

    check_result = dialect.add_constraint_warning(node, "check", check, "native")
    pk_result = dialect.add_constraint_warning(
        node, "primary_key", pk, "informational"
    )

    assert check_result is None
    assert pk_result is None