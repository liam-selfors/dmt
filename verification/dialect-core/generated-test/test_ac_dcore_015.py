# hotdocs-criterion: sha256:4077e241efb16f447ce394ee98865df8f2cc48f5063da591cc9e9acde4d041f9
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _build_node(mt):
    column = mt.Column(
        name="amount",
        type="bigint",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    check = mt.Check(name="ck_t_amount", expression="amount >= 0", enforcement="auto")
    pk = mt.KeyConstraint(name="pk_t", columns=["amount"], enforcement="auto")
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[column],
        primary_key=pk,
        unique_keys=[],
        foreign_keys=[],
        checks=[check],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )
    return node, check, pk


def test_ac_dcore_015_add_constraint_warning_returns_none():
    mt = _load_manifest_types()
    node, check, pk = _build_node(mt)
    dialect = dialect_core.BaseDialect()

    check_warning = dialect.add_constraint_warning(node, "check", check, "native")
    pk_warning = dialect.add_constraint_warning(
        node, "primary_key", pk, "informational"
    )

    assert check_warning is None
    assert pk_warning is None