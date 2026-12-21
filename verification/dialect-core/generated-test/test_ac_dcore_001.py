# hotdocs-criterion: sha256:a8f19bda5295d7367d5209a58bded342c1377dc4cae4dec36d3067bccb228d19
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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "manifest_types")


def _caps():
    base = dialect_core.BaseDialect().capabilities
    modes = dict(field(base, "modes"))
    defaults = dict(field(base, "defaults"))
    modes = {k: list(v) for k, v in modes.items()}
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    return dataclasses.replace(base, modes=modes, defaults=defaults)


def _node():
    mt = _manifest_types()

    def col(name, typ="bigint"):
        return mt.Column(
            name=name, type=typ, nullable=False, default=None, identity=False,
            description="", classification=None, tags=[], accepted_values=None,
            meta={}, renamed_from=None,
        )

    def fk(name, column, enforcement):
        return mt.ForeignKey(
            name=name, columns=[column], ref_unique_id="entity.shop.parent",
            referenced_columns=["id"], on_delete="no_action",
            on_update="no_action", cardinality="many_to_one", optional=False,
            enforcement=enforcement,
        )

    return mt.Node(
        unique_id="entity.shop.t", resource_type="entity", package="shop",
        name="t", database=None, schema="core", source_name=None,
        description="", subject_area=None, tags=[], owner=None, meta={},
        columns=[col("id"), col("a"), col("b"), col("c")],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[
            fk("fk_a", "a", "auto"),
            fk("fk_b", "b", "native"),
            fk("fk_c", "c", "test"),
        ],
        checks=[mt.Check(name="ck_t_1", expression="id >= 0", enforcement="auto")],
        indexes=[], physical={}, grants=[], renamed_from=None,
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


def test_ac_dcore_001_non_strict():
    result = dialect_core.resolve_enforcement(_node(), _caps(), strict=False)
    _check_modes(result)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "fk_b" in errors[0]
    assert "native" in errors[0]


def test_ac_dcore_001_strict():
    result = dialect_core.resolve_enforcement(_node(), _caps(), strict=True)
    _check_modes(result)
    errors = [str(e) for e in field(result, "errors")]
    assert any("fk_b" in e and "native" in e for e in errors), errors
    assert any("fk_c" in e and "strict_constraints" in e for e in errors), errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in errors), errors
    assert not any(
        ("pk_t" in e or "fk_a" in e) and "strict_constraints" in e for e in errors
    ), errors
    assert len(errors) > 1