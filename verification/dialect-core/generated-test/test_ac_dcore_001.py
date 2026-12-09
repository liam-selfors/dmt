# hotdocs-criterion: sha256:dd51e5dbd69f0692f4a4e0d344979f9944a62a1a2b504362b2c442f844d99a12
"""AC-DCORE-001: resolve_enforcement resolves every constraint to a mode and
reports unsupported / strict-only enforcement errors (R-DCORE-001)."""

import copy
import importlib.util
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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _capabilities():
    caps = copy.deepcopy(dialect_core.BaseDialect().capabilities)
    modes = dict(field(caps, "modes"))
    defaults = dict(field(caps, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    _set(caps, "modes", modes)
    _set(caps, "defaults", defaults)
    return caps


def _node():
    mt = _manifest_types()
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a", type="bigint"),
        mt.Column(name="b", type="bigint"),
        mt.Column(name="c", type="bigint"),
    ]
    fks = [
        mt.ForeignKey(
            name=name,
            columns=[col],
            ref_unique_id="entity.p.r",
            referenced_columns=["id"],
            enforcement=enf,
        )
        for name, col, enf in (
            ("fk_a", "a", "auto"),
            ("fk_b", "b", "native"),
            ("fk_c", "c", "test"),
        )
    ]
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        schema="s",
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        foreign_keys=fks,
        checks=[mt.Check(name="ck_t_1", expression="id > 0", enforcement="auto")],
    )


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def test_non_strict_resolution():
    result = dialect_core.resolve_enforcement(_node(), _capabilities(), strict=False)
    assert dict(field(result, "modes")) == EXPECTED_MODES
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "fk_b" in errors[0]
    assert "native" in errors[0]


def test_strict_resolution():
    result = dialect_core.resolve_enforcement(_node(), _capabilities(), strict=True)
    assert dict(field(result, "modes")) == EXPECTED_MODES
    errors = list(field(result, "errors"))
    assert any("fk_b" in e and "native" in e for e in errors), errors
    assert any("fk_c" in e and "strict_constraints" in e for e in errors), errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in errors), errors
    assert not any("pk_t" in e for e in errors), errors
    assert not any("fk_a" in e for e in errors), errors
    assert len(errors) > 1