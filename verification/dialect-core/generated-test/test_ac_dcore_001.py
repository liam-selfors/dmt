# hotdocs-criterion: sha256:df282b7ca0bd01b26e9bc4895327159a9c3f352548c6cd70cc26062fc546a1c5
"""AC-DCORE-001: resolve_enforcement resolves every constraint to a mode.

Covers: R-DCORE-001
"""
import dataclasses
import importlib.util
import sys
import types
from pathlib import Path
from typing import Any, Optional

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_TYPE_NAMES = ("Node", "Column", "KeyConstraint", "ForeignKey", "Check")


def _has_types(module):
    try:
        for name in _TYPE_NAMES:
            cls = getattr(module, name, None)
            if not (isinstance(cls, type) and dataclasses.is_dataclass(cls)):
                return False
        return True
    except Exception:
        return False


# Local stand-ins mirroring the manifest-types data documents, used only when
# the real manifest-types module cannot be located.
@dataclasses.dataclass
class _Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: str = "auto"


@dataclasses.dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclasses.dataclass
class _ForeignKey:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = dataclasses.field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclasses.dataclass
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    enforcement: str = "auto"


@dataclasses.dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: list = dataclasses.field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


def _local_types():
    return types.SimpleNamespace(
        Node=_Node,
        Column=_Column,
        KeyConstraint=_KeyConstraint,
        ForeignKey=_ForeignKey,
        Check=_Check,
    )


def _dependency_path():
    roots = []
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path.cwd().resolve() / "x")
    except Exception:
        pass
    for start in starts:
        for parent in start.parents:
            if parent not in roots:
                roots.append(parent)
    for root in roots:
        if root.name == "gen":
            base = root / "manifest-types"
        else:
            base = root / "gen" / "manifest-types"
        flat = base / "manifest_types.py"
        if flat.is_file():
            return flat
        package = base / "manifest_types" / "__init__.py"
        if package.is_file():
            return package
    return None


def _manifest_types():
    # Make sure the component has had a chance to load its dependencies.
    try:
        dialect_core.BaseDialect()
    except Exception:
        pass

    # 1. The module the component itself already loaded.
    candidates = [dialect_core]
    for value in list(vars(dialect_core).values()):
        if isinstance(value, types.ModuleType):
            candidates.append(value)
    named = sys.modules.get("manifest_types")
    if named is not None:
        candidates.append(named)
    candidates.extend(m for m in list(sys.modules.values()) if m is not None)
    for module in candidates:
        if _has_types(module):
            return module

    # 2. Load it from a gen directory, if one can be found.
    path = _dependency_path()
    if path is not None:
        try:
            module = load_module(str(path), "manifest_types")
            if _has_types(module):
                return module
        except Exception:
            pass

    # 3. Structural stand-ins with the documented fields.
    return _local_types()


@pytest.fixture(scope="module")
def mt():
    return _manifest_types()


@pytest.fixture()
def caps():
    base = dialect_core.BaseDialect().capabilities
    modes = {k: list(v) for k, v in dict(field(base, "modes")).items()}
    defaults = dict(field(base, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    return dataclasses.replace(base, modes=modes, defaults=defaults)


@pytest.fixture()
def node(mt):
    def fk(name, column, enforcement):
        return mt.ForeignKey(
            name=name,
            columns=[column],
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
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="a_id", type="bigint"),
            mt.Column(name="b_id", type="bigint"),
            mt.Column(name="c_id", type="bigint"),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        foreign_keys=[
            fk("fk_a", "a_id", "auto"),
            fk("fk_b", "b_id", "native"),
            fk("fk_c", "c_id", "test"),
        ],
        checks=[mt.Check(name="ck_t_1", expression="id > 0", enforcement="auto")],
        original_file_path="models/t.yml",
    )


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def test_modes_non_strict(node, caps):
    result = dialect_core.resolve_enforcement(node, caps, strict=False)
    assert dict(field(result, "modes")) == EXPECTED_MODES


def test_modes_strict(node, caps):
    result = dialect_core.resolve_enforcement(node, caps, strict=True)
    assert dict(field(result, "modes")) == EXPECTED_MODES


def test_non_strict_errors_one_message_for_fk_b(node, caps):
    result = dialect_core.resolve_enforcement(node, caps, strict=False)
    errors = list(field(result, "errors"))
    assert len(errors) == 1
    assert "fk_b" in errors[0]
    assert "native" in errors[0]
    dialect = field(caps, "dialect")
    assert errors[0] == (
        "fk_b: native enforcement of foreign_key is not supported on " + dialect
    )


def test_strict_errors_additionally_mention_test_constraints(node, caps):
    result = dialect_core.resolve_enforcement(node, caps, strict=True)
    errors = list(field(result, "errors"))
    dialect = field(caps, "dialect")

    # The non-strict error is still present.
    assert any("fk_b" in e and "native" in e for e in errors)

    strict_errors = [e for e in errors if "strict_constraints" in e]
    assert any("fk_c" in e for e in strict_errors)
    assert any("ck_t_1" in e for e in strict_errors)
    assert any("fk_b" in e for e in strict_errors)

    assert (
        "fk_c: foreign_key can only be enforced by dmt test on "
        + dialect
        + " (strict_constraints)"
    ) in errors
    assert (
        "ck_t_1: check can only be enforced by dmt test on "
        + dialect
        + " (strict_constraints)"
    ) in errors

    # Constraints not resolving to test produce no errors.
    assert not any("pk_t" in e for e in errors)
    assert not any("fk_a" in e for e in errors)


def test_default_strict_is_false(node, caps):
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1
    assert not any("strict_constraints" in e for e in errors)