# hotdocs-criterion: sha256:187a3ab68c5b225013bc82c6e8f3e42184ed7b49370a390596fad22a083a4d0a
"""AC-DCORE-001: resolve_enforcement resolves every constraint to a mode and
reports unsupported or strict-only constraints (R-DCORE-001)."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_dirs(slug):
    seen = []
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen":
                cand = p / slug
            else:
                cand = p / "gen" / slug
            if cand not in seen:
                seen.append(cand)
    return seen


def _find_module_file(slug):
    module_name = slug.replace("-", "_")
    for base in _candidate_dirs(slug):
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _manifest_types():
    module_name = "manifest_types"
    existing = sys.modules.get(module_name)
    if existing is not None and all(
        hasattr(existing, n) for n in ("Node", "Column", "KeyConstraint", "ForeignKey", "Check")
    ):
        return existing
    path = _find_module_file("manifest-types")
    if path is None:
        return None
    return load_module(str(path), module_name)


def _ns_types():
    def column(**kw):
        d = {
            "name": None, "type": None, "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {},
            "renamed_from": None, "default_sql": False, "default_printed": None,
        }
        d.update(kw)
        return SimpleNamespace(**d)

    def key(**kw):
        d = {"name": None, "columns": [], "enforcement": "auto"}
        d.update(kw)
        return SimpleNamespace(**d)

    def fk(**kw):
        d = {
            "name": None, "columns": [], "ref_unique_id": None,
            "referenced_columns": [], "on_delete": "no_action",
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": "auto",
        }
        d.update(kw)
        return SimpleNamespace(**d)

    def check(**kw):
        d = {"name": None, "expression": None, "enforcement": "auto"}
        d.update(kw)
        return SimpleNamespace(**d)

    def node(**kw):
        return SimpleNamespace(**kw)

    return SimpleNamespace(
        Column=column, KeyConstraint=key, ForeignKey=fk, Check=check, Node=node
    )


def _build_node():
    mt = _manifest_types()
    if mt is None:
        mt = _ns_types()
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a_id", type="bigint"),
        mt.Column(name="b_id", type="bigint"),
        mt.Column(name="c_id", type="bigint"),
        mt.Column(name="amount", type="integer"),
    ]
    pk = mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto")

    def fk(name, col, enforcement):
        return mt.ForeignKey(
            name=name,
            columns=[col],
            ref_unique_id="entity.shop.parent",
            referenced_columns=["id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement=enforcement,
        )

    fks = [
        fk("fk_a", "a_id", "auto"),
        fk("fk_b", "b_id", "native"),
        fk("fk_c", "c_id", "test"),
    ]
    checks = [mt.Check(name="ck_t_1", expression="amount >= 0", enforcement="auto")]
    return mt.Node(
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
        columns=columns,
        primary_key=pk,
        unique_keys=[],
        foreign_keys=fks,
        checks=checks,
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def _build_capabilities():
    base = dialect_core.BaseDialect().capabilities
    modes = dict(field(base, "modes"))
    defaults = dict(field(base, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    if isinstance(base, dict):
        caps = dict(base)
        caps["modes"] = modes
        caps["defaults"] = defaults
        return caps
    return dataclasses.replace(base, modes=modes, defaults=defaults)


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


@pytest.fixture
def node():
    return _build_node()


@pytest.fixture
def caps():
    return _build_capabilities()


def test_non_strict_modes_and_errors(node, caps):
    result = dialect_core.resolve_enforcement(node, caps, strict=False)
    modes = dict(field(result, "modes"))
    assert modes == EXPECTED_MODES
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "fk_b" in errors[0]
    assert "native" in errors[0]


def test_strict_modes_and_errors(node, caps):
    non_strict = dialect_core.resolve_enforcement(node, caps, strict=False)
    non_strict_errors = list(field(non_strict, "errors"))

    result = dialect_core.resolve_enforcement(node, caps, strict=True)
    modes = dict(field(result, "modes"))
    assert modes == EXPECTED_MODES
    errors = list(field(result, "errors"))

    for msg in non_strict_errors:
        assert msg in errors, errors
    assert any("fk_b" in e and "native" in e for e in errors), errors

    assert len(errors) > len(non_strict_errors), errors
    assert any("fk_c" in e and "strict_constraints" in e for e in errors), errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in errors), errors
    assert not any(
        "pk_t" in e and "strict_constraints" in e for e in errors
    ), errors
    assert not any(
        "fk_a" in e and "strict_constraints" in e for e in errors
    ), errors