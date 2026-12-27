# hotdocs-criterion: sha256:fd8a94de4719c26d48bec8859a3814aa908b65722d271bb21ca330b4958dafb6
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
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _capabilities():
    data = {
        "dialect": "ansi",
        "modes": {"primary_key": ["native"], "unique": ["native"],
                  "foreign_key": ["informational"], "check": []},
        "defaults": {"primary_key": "native", "unique": "native",
                     "foreign_key": "informational", "check": "test"},
        "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
        "alter_add": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
        "fk_actions": True, "transactional_ddl": True, "indexes": True,
        "identity": True, "comments": True, "grants": True, "rename_column": True,
        "rename_table": True, "alter_type": True, "constraint_names": True,
        "drop_constraint": True, "index_blocks_alter": False, "not_valid": False,
        "max_identifier_length": 63,
    }
    return dialect_core.Capabilities(**data)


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
            ref_unique_id="entity.shop.parent",
            referenced_columns=["id"],
            enforcement=enforcement,
        )

    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[
            fk("fk_a", "a_id", "auto"),
            fk("fk_b", "b_id", "native"),
            fk("fk_c", "c_id", "test"),
        ],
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


def _check_modes(result):
    modes = field(result, "modes")
    for name, mode in EXPECTED_MODES.items():
        assert name in modes, name
        assert modes[name] == mode, (name, modes[name])


def test_non_strict_resolution():
    result = dialect_core.resolve_enforcement(_node(), _capabilities(), strict=False)
    _check_modes(result)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "fk_b" in errors[0]
    assert "native" in errors[0]


def test_strict_resolution():
    caps = _capabilities()
    non_strict = dialect_core.resolve_enforcement(_node(), caps, strict=False)
    result = dialect_core.resolve_enforcement(_node(), caps, strict=True)
    _check_modes(result)
    errors = list(field(result, "errors"))
    for e in field(non_strict, "errors"):
        assert e in errors, (e, errors)
    assert any("fk_b" in e and "native" in e for e in errors), errors
    assert any("fk_c" in e and "strict_constraints" in e for e in errors), errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in errors), errors
    assert len(errors) > len(list(field(non_strict, "errors")))