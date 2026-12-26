# hotdocs-criterion: sha256:2c49456ac8045ac4949df92cdc09e6d5ac6dcc338aea02357f75fce75c7650a0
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _capabilities():
    base_caps = dialect_core.BaseDialect().capabilities
    modes = dict(field(base_caps, "modes"))
    defaults = dict(field(base_caps, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    if isinstance(base_caps, dict):
        caps = dict(base_caps)
        caps["modes"] = modes
        caps["defaults"] = defaults
        return caps
    return dataclasses.replace(base_caps, modes=modes, defaults=defaults)


def _node():
    mt = _manifest_types()
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a_id", type="bigint"),
        mt.Column(name="b_id", type="bigint"),
        mt.Column(name="c_id", type="bigint"),
        mt.Column(name="amount", type="integer"),
    ]

    def fk(name, col, enforcement):
        return mt.ForeignKey(
            name=name,
            columns=[col],
            ref_unique_id="entity.shop.other",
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
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[
            fk("fk_a", "a_id", "auto"),
            fk("fk_b", "b_id", "native"),
            fk("fk_c", "c_id", "test"),
        ],
        checks=[mt.Check(name="ck_t_1", expression="amount >= 0", enforcement="auto")],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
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


def test_resolve_enforcement_non_strict_and_strict():
    caps = _capabilities()
    node = _node()

    loose = dialect_core.resolve_enforcement(node, caps, strict=False)
    _check_modes(loose)
    loose_errors = list(field(loose, "errors"))
    assert len(loose_errors) == 1, loose_errors
    assert "fk_b" in loose_errors[0]
    assert "native" in loose_errors[0]

    strict = dialect_core.resolve_enforcement(node, caps, strict=True)
    _check_modes(strict)
    strict_errors = list(field(strict, "errors"))
    assert any("fk_b" in e and "native" in e for e in strict_errors), strict_errors
    assert any("fk_c" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert len(strict_errors) > len(loose_errors)