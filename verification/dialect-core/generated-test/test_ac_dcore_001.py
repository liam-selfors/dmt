# hotdocs-criterion: sha256:9c562bff3a2ea484d270eb7b42f0f7f13baad2142bf3acc6714f85d6116fcee5
import copy
import dataclasses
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
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, "manifest_types")


def _capabilities():
    base_caps = dialect_core.BaseDialect().capabilities
    modes = copy.deepcopy(field(base_caps, "modes"))
    defaults = copy.deepcopy(field(base_caps, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    if isinstance(base_caps, dict):
        caps = copy.deepcopy(base_caps)
        caps["modes"] = modes
        caps["defaults"] = defaults
        return caps
    return dataclasses.replace(copy.deepcopy(base_caps), modes=modes, defaults=defaults)


def _node():
    mt = _manifest_types()

    def fk(name, enforcement):
        return mt.ForeignKey(
            name=name,
            columns=["parent_id"],
            ref_unique_id="entity.shop.parent",
            referenced_columns=["id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement=enforcement,
        )

    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="parent_id", type="bigint", nullable=True),
            mt.Column(name="amount", type="integer", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[fk("fk_a", "auto"), fk("fk_b", "native"), fk("fk_c", "test")],
        checks=[mt.Check(name="ck_t_1", expression="amount >= 0", enforcement="auto")],
        original_file_path="models/t.yml",
    )


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}

EXPECTED_KINDS = {
    "pk_t": "primary_key",
    "fk_a": "foreign_key",
    "fk_b": "foreign_key",
    "fk_c": "foreign_key",
    "ck_t_1": "check",
}


def _check_modes(result):
    modes = dict(field(result, "modes"))
    assert modes == EXPECTED_MODES
    kinds = dict(field(result, "kinds"))
    assert kinds == EXPECTED_KINDS


def test_non_strict_resolution():
    result = dialect_core.resolve_enforcement(_node(), _capabilities(), strict=False)
    _check_modes(result)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "fk_b" in errors[0]
    assert "native" in errors[0]


def test_strict_resolution():
    result = dialect_core.resolve_enforcement(_node(), _capabilities(), strict=True)
    _check_modes(result)
    errors = list(field(result, "errors"))
    assert any("fk_b" in e and "native" in e for e in errors), errors
    assert any("fk_c" in e and "strict_constraints" in e for e in errors), errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in errors), errors
    assert not any("pk_t" in e for e in errors), errors
    assert not any("fk_a" in e for e in errors), errors
    assert len(errors) > 1