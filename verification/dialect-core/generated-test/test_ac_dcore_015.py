# hotdocs-criterion: sha256:c161985bf446b92e00c7754777f9b20f0d858b5be9d7f014c493b719d077ab64
import importlib.util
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
    try:
        gen = next(
            p for p in Path(dialect_core.__file__).resolve().parents
            if p.name == "gen"
        )
    except StopIteration:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return None
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(path, "manifest_types")


def _build():
    mt = _manifest_types()
    if mt is not None:
        column = mt.Column(
            name="amount", type="bigint", nullable=True, default=None,
            identity=False, description="", classification=None, tags=[],
            accepted_values=None, meta={}, renamed_from=None,
        )
        check = mt.Check(name="ck_t_amount", expression="amount >= 0",
                         enforcement="auto")
        pk = mt.KeyConstraint(name="pk_t", columns=["amount"],
                              enforcement="auto")
        node = mt.Node(
            unique_id="entity.shop.t", resource_type="entity", package="shop",
            name="t", database=None, schema="core", source_name=None,
            description="", subject_area=None, tags=[], owner=None, meta={},
            columns=[column], primary_key=pk, unique_keys=[],
            foreign_keys=[], checks=[check], indexes=[], physical={},
            grants=[], renamed_from=None, original_file_path="models/t.yml",
        )
        return node, check, pk
    column = SimpleNamespace(
        name="amount", type="bigint", nullable=True, default=None,
        identity=False, description="", classification=None, tags=[],
        accepted_values=None, meta={}, renamed_from=None,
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


def test_ac_dcore_015_add_constraint_warning_returns_none():
    dialect = dialect_core.BaseDialect()
    node, check, pk = _build()

    result_check = dialect.add_constraint_warning(node, "check", check, "native")
    result_pk = dialect.add_constraint_warning(
        node, "primary_key", pk, "informational"
    )

    assert result_check is None
    assert result_pk is None