# hotdocs-criterion: sha256:94f8c90dfca08baa1d2cf81feed85aa490d74c57bd579c4fa086fd8fac202cab
import copy
import dataclasses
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


def _capabilities():
    base = dialect_core.BaseDialect().capabilities
    modes = copy.deepcopy(field(base, "modes"))
    defaults = copy.deepcopy(field(base, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    return dataclasses.replace(base, modes=modes, defaults=defaults)


def _node():
    mt = _manifest_types()
    fks = []
    for name, mode in (("fk_a", "auto"), ("fk_b", "native"), ("fk_c", "test")):
        fks.append(
            mt.ForeignKey(
                name=name,
                columns=["ref_id"],
                ref_unique_id="entity.shop.parent",
                referenced_columns=["id"],
                enforcement=mode,
            )
        )
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="ref_id", type="bigint"),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=fks,
        checks=[mt.Check(name="ck_t_1", expression="id >= 0", enforcement="auto")],
        indexes=[],
        original_file_path="models/t.yml",
    )


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def test_ac_dcore_001_non_strict():
    result = dialect_core.resolve_enforcement(_node(), _capabilities(), strict=False)
    modes = dict(field(result, "modes"))
    assert modes == EXPECTED_MODES
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "fk_b" in errors[0]
    assert "native" in errors[0]


def test_ac_dcore_001_strict():
    result = dialect_core.resolve_enforcement(_node(), _capabilities(), strict=True)
    modes = dict(field(result, "modes"))
    assert modes == EXPECTED_MODES
    errors = list(field(result, "errors"))
    assert any("fk_b" in e and "native" in e for e in errors), errors
    assert any("fk_c" in e and "strict_constraints" in e for e in errors), errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in errors), errors
    assert not any("pk_t" in e for e in errors), errors
    assert not any("fk_a" in e for e in errors), errors
    assert len(errors) > 1