# hotdocs-criterion: sha256:39e31dbbcd9ed7fdaf4d8e2d71f777d1f2ebf6f512543cb38d3fe67a4f1d25de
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


def _find_dependency(slug):
    module_name = slug.replace("-", "_")
    here = Path(dialect_core.__file__).resolve()
    gen = next((p for p in here.parents if p.name == "gen"), None)
    candidates = []
    if gen is not None:
        base = gen / slug
        candidates.append(base / (module_name + ".py"))
        candidates.append(base / module_name / "__init__.py")
    for path in candidates:
        if path.is_file():
            existing = sys.modules.get(module_name)
            if existing is not None:
                existing_file = getattr(existing, "__file__", None)
                if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                    return existing
            return load_module(str(path), module_name)
    return None


def _build_node():
    mt = _find_dependency("manifest-types")
    if mt is None:
        from types import SimpleNamespace as NS

        column = NS(
            name="amount", type="bigint", nullable=True, default=None,
            identity=False, description="", classification=None, tags=[],
            accepted_values=None, meta={}, renamed_from=None,
        )
        check = NS(name="ck_t_amount", expression="amount >= 0", enforcement="auto")
        pk = NS(name="pk_t", columns=["amount"], enforcement="auto")
        node = NS(
            unique_id="entity.p.t", resource_type="entity", package="p", name="t",
            database=None, schema="core", source_name=None, description="",
            subject_area=None, tags=[], owner=None, meta={}, columns=[column],
            primary_key=pk, unique_keys=[], foreign_keys=[], checks=[check],
            indexes=[], physical={}, grants=[], renamed_from=None,
            original_file_path="models/t.yml",
        )
        return node, check, pk
    column = mt.Column(name="amount", type="bigint")
    check = mt.Check(name="ck_t_amount", expression="amount >= 0")
    pk = mt.KeyConstraint(name="pk_t", columns=["amount"])
    node = mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        schema="core",
        columns=[column],
        primary_key=pk,
        checks=[check],
        original_file_path="models/t.yml",
    )
    return node, check, pk


def test_ac_dcore_015_add_constraint_warning_returns_none():
    node, check, pk = _build_node()
    dialect = dialect_core.BaseDialect()

    result_check = dialect.add_constraint_warning(node, "check", check, "native")
    result_pk = dialect.add_constraint_warning(node, "primary_key", pk, "informational")

    assert result_check is None
    assert result_pk is None