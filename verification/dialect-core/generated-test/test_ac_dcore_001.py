# hotdocs-criterion: sha256:2f2c0da1608df78fc8a7ebb3bc5715363d890644e6118fe8858f5da6c3438dbc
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


mt = _load_manifest_types()


def _caps():
    return dialect_core.Capabilities(
        dialect="ansi",
        modes={
            "primary_key": ["native"],
            "unique": ["native"],
            "foreign_key": ["informational"],
            "check": [],
        },
        defaults={
            "primary_key": "native",
            "unique": "native",
            "foreign_key": "informational",
            "check": "test",
        },
        inline={"primary_key": True, "unique": True, "foreign_key": True, "check": True},
        alter_add={"primary_key": True, "unique": True, "foreign_key": True, "check": True},
        fk_actions=True,
        transactional_ddl=True,
        indexes=True,
        identity=True,
        comments=True,
        grants=True,
        rename_column=True,
        rename_table=True,
        alter_type=True,
        constraint_names=True,
        drop_constraint=True,
        max_identifier_length=63,
    )


def _column(name):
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


def _fk(name, column, enforcement):
    return mt.ForeignKey(
        name=name,
        columns=[column],
        ref_unique_id="entity.shop.parent",
        referenced_columns=["id"],
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement=enforcement,
    )


def _node():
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
        columns=[_column("id"), _column("a_id"), _column("b_id"), _column("c_id")],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[
            _fk("fk_a", "a_id", "auto"),
            _fk("fk_b", "b_id", "native"),
            _fk("fk_c", "c_id", "test"),
        ],
        checks=[mt.Check(name="ck_t_1", expression="id >= 0", enforcement="auto")],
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

FK_B_MSG = "fk_b: native enforcement of foreign_key is not supported on ansi"


def test_non_strict_resolution():
    result = dialect_core.resolve_enforcement(_node(), _caps(), strict=False)
    modes = dict(field(result, "modes"))
    assert modes == EXPECTED_MODES
    kinds = dict(field(result, "kinds"))
    assert kinds["pk_t"] == "primary_key"
    assert kinds["fk_a"] == "foreign_key"
    assert kinds["fk_b"] == "foreign_key"
    assert kinds["fk_c"] == "foreign_key"
    assert kinds["ck_t_1"] == "check"
    errors = list(field(result, "errors"))
    assert len(errors) == 1
    assert "fk_b" in errors[0]
    assert "native" in errors[0]
    assert errors[0] == FK_B_MSG


def test_strict_resolution():
    result = dialect_core.resolve_enforcement(_node(), _caps(), strict=True)
    modes = dict(field(result, "modes"))
    assert modes == EXPECTED_MODES
    errors = list(field(result, "errors"))

    # The non-strict error is still present.
    assert any("fk_b" in e and "native" in e for e in errors)
    assert FK_B_MSG in errors

    # Strict errors for constraints resolving to test.
    fk_c_strict = [e for e in errors if "fk_c" in e and "strict_constraints" in e]
    ck_strict = [e for e in errors if "ck_t_1" in e and "strict_constraints" in e]
    assert len(fk_c_strict) == 1
    assert len(ck_strict) == 1
    assert fk_c_strict[0] == (
        "fk_c: foreign_key can only be enforced by dmt test on ansi (strict_constraints)"
    )
    assert ck_strict[0] == (
        "ck_t_1: check can only be enforced by dmt test on ansi (strict_constraints)"
    )

    # Constraints not resolving to test produce no strict error.
    assert not any(e.startswith("pk_t") for e in errors)
    assert not any(e.startswith("fk_a") for e in errors)

    # Strict adds errors beyond the non-strict set.
    non_strict = list(
        field(dialect_core.resolve_enforcement(_node(), _caps(), strict=False), "errors")
    )
    assert len(errors) > len(non_strict)
    for e in non_strict:
        assert e in errors