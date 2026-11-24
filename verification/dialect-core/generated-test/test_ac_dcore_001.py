# hotdocs-criterion: sha256:50a56f2b169adbf35f8ef9c93cd4ab944ef5d7bb947b1e1ced57445acbe150e2
import copy
import dataclasses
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    repo_gen = Path(os.getcwd()) / "gen" / "manifest-types"
    base = repo_gen if repo_gen.is_dir() else gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    # Fall back to tool copy if the repo-root path does not exist as a file
    if not path.is_file():
        flat = gen / "manifest-types" / "manifest_types.py"
        path = flat if flat.is_file() else gen / "manifest-types" / "manifest_types" / "__init__.py"
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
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
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="a_id", type="bigint"),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        foreign_keys=[
            mt.ForeignKey(name="fk_a", columns=["a_id"], ref_unique_id="entity.shop.a",
                          referenced_columns=["id"], enforcement="auto"),
            mt.ForeignKey(name="fk_b", columns=["a_id"], ref_unique_id="entity.shop.a",
                          referenced_columns=["id"], enforcement="native"),
            mt.ForeignKey(name="fk_c", columns=["a_id"], ref_unique_id="entity.shop.a",
                          referenced_columns=["id"], enforcement="test"),
        ],
        checks=[mt.Check(name="ck_t_1", expression="id >= 0", enforcement="auto")],
        original_file_path="models/t.yml",
    )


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
    kinds = field(result, "kinds")
    assert kinds["pk_t"] == "primary_key"
    assert kinds["fk_a"] == "foreign_key"
    assert kinds["fk_b"] == "foreign_key"
    assert kinds["fk_c"] == "foreign_key"
    assert kinds["ck_t_1"] == "check"


def test_resolve_enforcement_non_strict_and_strict():
    caps = _capabilities()

    lax = dialect_core.resolve_enforcement(_node(), caps, strict=False)
    _check_modes(lax)
    lax_errors = list(field(lax, "errors"))
    assert len(lax_errors) == 1, lax_errors
    assert "fk_b" in lax_errors[0]
    assert "native" in lax_errors[0]
    assert all("strict_constraints" not in e for e in lax_errors)

    strict = dialect_core.resolve_enforcement(_node(), caps, strict=True)
    _check_modes(strict)
    strict_errors = list(field(strict, "errors"))
    assert any("fk_b" in e and "native" in e for e in strict_errors), strict_errors
    assert any("fk_c" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert len(strict_errors) > len(lax_errors)
    assert not any("pk_t" in e for e in strict_errors), strict_errors
    assert not any("fk_a" in e for e in strict_errors), strict_errors