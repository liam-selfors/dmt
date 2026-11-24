# hotdocs-criterion: sha256:b3aae3b3ae4c817dfe0fe84e21dfc5ee216e66833e05037e706a5e3163891735
import dataclasses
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(path, "manifest_types")


def _capabilities():
    base_caps = dialect_core.BaseDialect().capabilities
    modes = dict(field(base_caps, "modes"))
    defaults = dict(field(base_caps, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    return dataclasses.replace(base_caps, modes=modes, defaults=defaults)


def _node():
    mt = _load_manifest_types()
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a_id", type="bigint"),
        mt.Column(name="b_id", type="bigint"),
        mt.Column(name="c_id", type="bigint"),
    ]
    pk = mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto")
    fks = [
        mt.ForeignKey(
            name="fk_a",
            columns=["a_id"],
            ref_unique_id="entity.shop.a",
            referenced_columns=["id"],
            enforcement="auto",
        ),
        mt.ForeignKey(
            name="fk_b",
            columns=["b_id"],
            ref_unique_id="entity.shop.b",
            referenced_columns=["id"],
            enforcement="native",
        ),
        mt.ForeignKey(
            name="fk_c",
            columns=["c_id"],
            ref_unique_id="entity.shop.c",
            referenced_columns=["id"],
            enforcement="test",
        ),
    ]
    checks = [mt.Check(name="ck_t_1", expression="id >= 0", enforcement="auto")]
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=columns,
        primary_key=pk,
        foreign_keys=fks,
        checks=checks,
        original_file_path="models/t.yml",
    )


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def _assert_modes(result):
    modes = field(result, "modes")
    for name, mode in EXPECTED_MODES.items():
        assert modes[name] == mode, (name, modes)


def test_ac_dcore_001_resolve_enforcement_modes_and_errors():
    caps = _capabilities()
    node = _node()

    non_strict = dialect_core.resolve_enforcement(node, caps, strict=False)
    _assert_modes(non_strict)
    errors = list(field(non_strict, "errors"))
    assert len(errors) == 1, errors
    assert "fk_b" in errors[0]
    assert "native" in errors[0]

    strict = dialect_core.resolve_enforcement(node, caps, strict=True)
    _assert_modes(strict)
    strict_errors = list(field(strict, "errors"))
    assert any("fk_b" in e and "native" in e for e in strict_errors), strict_errors
    assert any(
        "fk_c" in e and "strict_constraints" in e for e in strict_errors
    ), strict_errors
    assert any(
        "ck_t_1" in e and "strict_constraints" in e for e in strict_errors
    ), strict_errors
    assert len(strict_errors) > len(errors)