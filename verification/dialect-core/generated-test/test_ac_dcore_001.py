# hotdocs-criterion: sha256:8b817372f640169ad9b3c035abdf2415bf91611e3ebdd47febb621a51032b4e7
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
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build_node(mt):
    cols = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a_id", type="bigint"),
        mt.Column(name="b_id", type="bigint"),
        mt.Column(name="c_id", type="bigint"),
        mt.Column(name="amount", type="integer"),
    ]
    pk = mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto")
    fks = [
        mt.ForeignKey(name="fk_a", columns=["a_id"], ref_unique_id="entity.p.a",
                      referenced_columns=["id"], enforcement="auto"),
        mt.ForeignKey(name="fk_b", columns=["b_id"], ref_unique_id="entity.p.b",
                      referenced_columns=["id"], enforcement="native"),
        mt.ForeignKey(name="fk_c", columns=["c_id"], ref_unique_id="entity.p.c",
                      referenced_columns=["id"], enforcement="test"),
    ]
    checks = [mt.Check(name="ck_t_1", expression="amount >= 0", enforcement="auto")]
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        schema="core",
        columns=cols,
        primary_key=pk,
        foreign_keys=fks,
        checks=checks,
        original_file_path="models/t.yml",
    )


def _build_caps():
    base = dialect_core.BaseDialect().capabilities
    modes = copy.deepcopy(dict(field(base, "modes")))
    defaults = copy.deepcopy(dict(field(base, "defaults")))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    if isinstance(base, dict):
        caps = copy.deepcopy(base)
        caps["modes"] = modes
        caps["defaults"] = defaults
        return caps
    return dataclasses.replace(copy.deepcopy(base), modes=modes, defaults=defaults)


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def test_resolve_enforcement_modes_and_errors():
    mt = _manifest_types()
    node = _build_node(mt)
    caps = _build_caps()

    loose = dialect_core.resolve_enforcement(node, caps, strict=False)
    strict = dialect_core.resolve_enforcement(node, caps, strict=True)

    for result in (loose, strict):
        modes = dict(field(result, "modes"))
        for name, mode in EXPECTED_MODES.items():
            assert modes.get(name) == mode, (name, modes)

    loose_errors = list(field(loose, "errors"))
    assert len(loose_errors) == 1, loose_errors
    assert "fk_b" in loose_errors[0]
    assert "native" in loose_errors[0]

    strict_errors = list(field(strict, "errors"))
    assert any("fk_b" in e and "native" in e for e in strict_errors), strict_errors
    assert any("fk_c" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert len(strict_errors) > len(loose_errors)