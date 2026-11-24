# hotdocs-criterion: sha256:34647d94ee1b213e0921c90002beae8175c9ef697d487e4bfc8276308c92cc2a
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
    here = Path(dialect_core.__file__).resolve()
    gen = next(p for p in here.parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _capabilities():
    base = dialect_core.BaseDialect().capabilities
    modes = dict(field(base, "modes"))
    defaults = dict(field(base, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    return dataclasses.replace(base, modes=modes, defaults=defaults)


def _node():
    mt = _manifest_types()
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a_id", type="bigint"),
        mt.Column(name="b_id", type="bigint"),
        mt.Column(name="c_id", type="bigint"),
        mt.Column(name="amount", type="integer"),
    ]
    pk = mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto")
    fks = [
        mt.ForeignKey(name="fk_a", columns=["a_id"], ref_unique_id="entity.shop.a",
                      referenced_columns=["id"], enforcement="auto"),
        mt.ForeignKey(name="fk_b", columns=["b_id"], ref_unique_id="entity.shop.b",
                      referenced_columns=["id"], enforcement="native"),
        mt.ForeignKey(name="fk_c", columns=["c_id"], ref_unique_id="entity.shop.c",
                      referenced_columns=["id"], enforcement="test"),
    ]
    checks = [mt.Check(name="ck_t_1", expression="amount >= 0", enforcement="auto")]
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


def test_ac_dcore_001_resolve_enforcement():
    caps = _capabilities()
    node = _node()

    loose = dialect_core.resolve_enforcement(node, caps, strict=False)
    strict = dialect_core.resolve_enforcement(node, caps, strict=True)

    for result in (loose, strict):
        modes = dict(field(result, "modes"))
        assert modes == EXPECTED_MODES

    loose_errors = list(field(loose, "errors"))
    assert len(loose_errors) == 1
    assert "fk_b" in loose_errors[0]
    assert "native" in loose_errors[0]

    strict_errors = list(field(strict, "errors"))
    assert any("fk_b" in e and "native" in e for e in strict_errors)
    assert any("fk_c" in e and "strict_constraints" in e for e in strict_errors)
    assert any("ck_t_1" in e and "strict_constraints" in e for e in strict_errors)
    assert len(strict_errors) > len(loose_errors)
    assert not any("pk_t" in e for e in strict_errors)
    assert not any("fk_a" in e for e in strict_errors)