# hotdocs-criterion: sha256:22c1591385177133c0e672a1343178fa538b368a516fb10d95b128a17b4a4db3
import copy
import dataclasses
import importlib.util
import sys
from pathlib import Path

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


def _manifest_types():
    here = Path(dialect_core.__file__).resolve()
    gen = next((p for p in here.parents if p.name == "gen"), None)
    candidates = []
    if gen is not None:
        base = gen / "manifest-types"
        candidates.append(base / "manifest_types.py")
        candidates.append(base / "manifest_types" / "__init__.py")
    path = next((c for c in candidates if c.is_file()), None)
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None or (
            existing_file and Path(existing_file).resolve() == path.resolve()
        ):
            return existing
    if path is None:
        pytest.skip("manifest-types module not found")
    return load_module(str(path), "manifest_types")


def _column(mt, name):
    return mt.Column(
        name=name,
        type="bigint",
        nullable=False,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _fk(mt, name, enforcement):
    return mt.ForeignKey(
        name=name,
        columns=["ref_id"],
        ref_unique_id="entity.shop.parent",
        referenced_columns=["id"],
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement=enforcement,
    )


def _node(mt):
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
        columns=[_column(mt, "id"), _column(mt, "ref_id")],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[
            _fk(mt, "fk_a", "auto"),
            _fk(mt, "fk_b", "native"),
            _fk(mt, "fk_c", "test"),
        ],
        checks=[mt.Check(name="ck_t_1", expression="id >= 0", enforcement="auto")],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def _capabilities():
    base = dialect_core.BaseDialect().capabilities
    modes = copy.deepcopy(dict(field(base, "modes")))
    defaults = copy.deepcopy(dict(field(base, "defaults")))
    modes["foreign_key"] = ["informational"]
    modes["check"] = []
    defaults["foreign_key"] = "informational"
    defaults["check"] = "test"
    if dataclasses.is_dataclass(base):
        return dataclasses.replace(base, modes=modes, defaults=defaults)
    caps = copy.deepcopy(dict(base))
    caps["modes"] = modes
    caps["defaults"] = defaults
    return dialect_core.Capabilities(**caps)


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def _check_modes(result):
    modes = field(result, "modes")
    for name, mode in EXPECTED_MODES.items():
        assert modes[name] == mode, (name, modes)


def test_resolve_enforcement_non_strict_and_strict():
    mt = _manifest_types()
    caps = _capabilities()

    loose = dialect_core.resolve_enforcement(_node(mt), caps, strict=False)
    _check_modes(loose)
    loose_errors = list(field(loose, "errors"))
    assert len(loose_errors) == 1, loose_errors
    assert "fk_b" in loose_errors[0]
    assert "native" in loose_errors[0]

    strict = dialect_core.resolve_enforcement(_node(mt), caps, strict=True)
    _check_modes(strict)
    strict_errors = list(field(strict, "errors"))
    assert any("fk_b" in e and "native" in e for e in strict_errors), strict_errors
    assert any(
        "fk_c" in e and "strict_constraints" in e for e in strict_errors
    ), strict_errors
    assert any(
        "ck_t_1" in e and "strict_constraints" in e for e in strict_errors
    ), strict_errors
    assert len(strict_errors) > len(loose_errors)
    assert not any(
        "pk_t" in e for e in strict_errors
    ), strict_errors
    assert not any(
        "fk_a" in e for e in strict_errors
    ), strict_errors