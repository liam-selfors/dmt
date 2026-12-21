# hotdocs-criterion: sha256:1e0654f377c7851ec641a1c84a1d28bb5df6cacfd1f32ef39a062f1d262a37dd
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
    modes = {
        "primary_key": ["native"],
        "unique": ["native"],
        "foreign_key": ["informational"],
        "check": [],
    }
    defaults = {
        "primary_key": "native",
        "unique": "native",
        "foreign_key": "informational",
        "check": "test",
    }
    caps = dataclasses.replace(base_caps, modes=modes, defaults=defaults)
    assert isinstance(caps, dialect_core.Capabilities)
    return caps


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
            ref_unique_id="entity.p.r",
            referenced_columns=["id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement=enforcement,
        )

    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="s",
        source_name=None,
        description="",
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
        original_file_path="models/t.yml",
    )


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def test_resolve_enforcement_non_strict_and_strict():
    caps = _capabilities()

    loose = dialect_core.resolve_enforcement(_node(), caps, strict=False)
    assert dict(field(loose, "modes")) == EXPECTED_MODES
    loose_errors = list(field(loose, "errors"))
    assert len(loose_errors) == 1, loose_errors
    assert "fk_b" in loose_errors[0]
    assert "native" in loose_errors[0]

    strict = dialect_core.resolve_enforcement(_node(), caps, strict=True)
    assert dict(field(strict, "modes")) == EXPECTED_MODES
    strict_errors = list(field(strict, "errors"))

    assert any("fk_b" in e and "native" in e for e in strict_errors), strict_errors
    assert any("fk_c" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert len(strict_errors) > len(loose_errors)
    assert not any("pk_t" in e for e in strict_errors), strict_errors
    assert not any("fk_a" in e for e in strict_errors), strict_errors