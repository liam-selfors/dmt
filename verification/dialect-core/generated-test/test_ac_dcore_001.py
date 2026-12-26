# hotdocs-criterion: sha256:58c493043e53998ca11005f6b29523091448c43872fb8e288264b5365838be36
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
    resolved = path.resolve()
    # Reuse any already-loaded copy of the same file so classes are shared.
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if f:
            try:
                if Path(f).resolve() == resolved:
                    return mod
            except (OSError, ValueError):
                continue
    return load_module(str(path), "manifest_types")


def _capabilities():
    base = dialect_core.BaseDialect().capabilities
    modes = dict(field(base, "modes"))
    defaults = dict(field(base, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    if dataclasses.is_dataclass(base):
        return dataclasses.replace(base, modes=modes, defaults=defaults)
    data = {
        "dialect": "ansi",
        "modes": modes,
        "defaults": defaults,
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

    def fk(name, enforcement):
        return mt.ForeignKey(
            name=name,
            columns=["parent_id"],
            ref_unique_id="entity.p.parent",
            referenced_columns=["id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement=enforcement,
        )

    columns = [
        mt.Column(name="id", type="bigint", nullable=False, default=None,
                  identity=False, description="", classification=None, tags=[],
                  accepted_values=None, meta={}, renamed_from=None),
        mt.Column(name="parent_id", type="bigint", nullable=True, default=None,
                  identity=False, description="", classification=None, tags=[],
                  accepted_values=None, meta={}, renamed_from=None),
    ]
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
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
        foreign_keys=[fk("fk_a", "auto"), fk("fk_b", "native"), fk("fk_c", "test")],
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


def _check_modes(result):
    modes = field(result, "modes")
    for name, mode in EXPECTED_MODES.items():
        assert modes[name] == mode, (name, modes)


def test_ac_dcore_001_resolve_enforcement_non_strict_and_strict():
    caps = _capabilities()

    lenient = dialect_core.resolve_enforcement(_node(), caps, strict=False)
    _check_modes(lenient)
    errors = list(field(lenient, "errors"))
    assert len(errors) == 1, errors
    assert "fk_b" in errors[0]
    assert "native" in errors[0]

    strict = dialect_core.resolve_enforcement(_node(), caps, strict=True)
    _check_modes(strict)
    serrors = list(field(strict, "errors"))
    assert any("fk_b" in e and "native" in e for e in serrors), serrors
    assert any("fk_c" in e and "strict_constraints" in e for e in serrors), serrors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in serrors), serrors
    assert len(serrors) > len(errors)