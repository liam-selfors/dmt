# hotdocs-criterion: sha256:ded45bb26fd269a39b5d75852c2c4fc376c701f73c6e8e5863aac058e97fe6a6
"""AC-DCORE-014 (covers R-DCORE-003).

A dialect that overrides only ``string_literal`` changes how
``comment_table`` and ``accepted_value_checks`` render string values, and the
module function ``accepted_value_checks(o, literal=...)`` gives the same check.
"""
import importlib.util
import os
import sys
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# --- stand-ins with the documented manifest-types fields, used only when the
# --- real manifest-types module cannot be located at all


@dataclass
class _StandInColumn:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclass
class _StandInNode:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


def _build_orders(column_cls, node_cls):
    status = column_cls(
        name="status",
        type="string",
        accepted_values=["new", "it's"],
    )
    return node_cls(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Orders",
        columns=[status],
        original_file_path="models/orders.yml",
    )


def _has_types(obj):
    try:
        return isinstance(getattr(obj, "Node", None), type) and isinstance(
            getattr(obj, "Column", None), type
        )
    except Exception:
        return False


def _from_dialect_core():
    """Node/Column as dialect_core itself holds them, if it exposes them."""
    if _has_types(dialect_core):
        return dialect_core
    try:
        values = list(vars(dialect_core).values())
    except Exception:
        values = []
    for value in values:
        if isinstance(value, types.ModuleType) and _has_types(value):
            try:
                if hasattr(value, "manifest_to_dict") or hasattr(value, "Manifest"):
                    return value
            except Exception:
                continue
    return None


def _from_sys_modules():
    """The manifest-types module the component has already loaded, if any."""
    named = sys.modules.get("manifest_types")
    if named is not None and _has_types(named):
        return named
    for module in list(sys.modules.values()):
        if not isinstance(module, types.ModuleType):
            continue
        if not _has_types(module):
            continue
        try:
            if hasattr(module, "manifest_to_dict") and hasattr(module, "Manifest"):
                return module
        except Exception:
            continue
    return None


def _from_triggered_load():
    """Make the component load its dependency, then find it."""
    try:
        probe = _build_orders(_StandInColumn, _StandInNode)
        checks = list(dialect_core.accepted_value_checks(probe))
    except Exception:
        checks = []
    for check in checks:
        if isinstance(check, dict):
            continue
        module = sys.modules.get(type(check).__module__)
        if module is not None and _has_types(module):
            return module
    return _from_dialect_core() or _from_sys_modules()


def _candidate_roots():
    seen = []
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(os.getcwd()).resolve() / "_")
    except Exception:
        pass
    try:
        starts.append(Path(__file__).resolve())
    except Exception:
        pass
    for start in starts:
        for parent in start.parents:
            gen = parent if parent.name == "gen" else parent / "gen"
            if gen not in seen:
                seen.append(gen)
    return seen


def _from_file():
    for gen in _candidate_roots():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        package = base / "manifest_types" / "__init__.py"
        try:
            if flat.is_file():
                path = flat
            elif package.is_file():
                path = package
            else:
                continue
        except OSError:
            continue
        previous = sys.modules.get("manifest_types")
        try:
            module = load_module(str(path), "manifest_types")
        except Exception:
            if previous is not None:
                sys.modules["manifest_types"] = previous
            else:
                sys.modules.pop("manifest_types", None)
            continue
        if _has_types(module):
            return module
    return None


def _node_types():
    """(Column, Node): manifest-types' own classes when they can be found."""
    for finder in (_from_dialect_core, _from_sys_modules, _from_triggered_load, _from_file):
        try:
            module = finder()
        except Exception:
            module = None
        if module is not None:
            return module.Column, module.Node
    return _StandInColumn, _StandInNode


def _angle():
    """An instance of Angle: BaseDialect with only string_literal overridden."""

    class Angle(dialect_core.BaseDialect):
        def string_literal(self, v):
            return "<" + v + ">"

    return Angle()


@pytest.fixture
def orders():
    column_cls, node_cls = _node_types()
    return _build_orders(column_cls, node_cls)


def _single_check(checks):
    checks = list(checks)
    assert len(checks) == 1
    return checks[0]


def test_base_dialect_uses_sql_string(orders):
    base = dialect_core.BaseDialect()

    assert base.string_literal("it's") == "'it''s'"
    assert list(base.comment_table(orders)) == [
        "COMMENT ON TABLE core.orders IS 'Orders'"
    ]

    check = _single_check(base.accepted_value_checks(orders))
    assert field(check, "name") == "ck_orders_status_values"
    assert field(check, "expression") == "status IN ('new', 'it''s')"


def test_angle_override_is_used_by_renderers(orders):
    angle = _angle()

    assert angle.string_literal("it's") == "<it's>"
    assert list(angle.comment_table(orders)) == [
        "COMMENT ON TABLE core.orders IS <Orders>"
    ]

    check = _single_check(angle.accepted_value_checks(orders))
    assert field(check, "name") == "ck_orders_status_values"
    assert field(check, "expression") == "status IN (<new>, <it's>)"


def test_module_function_with_literal_matches_angle(orders):
    from_dialect = _single_check(_angle().accepted_value_checks(orders))
    from_module = _single_check(
        dialect_core.accepted_value_checks(orders, literal=_angle().string_literal)
    )

    assert field(from_module, "name") == "ck_orders_status_values"
    assert field(from_module, "expression") == "status IN (<new>, <it's>)"
    assert field(from_module, "name") == field(from_dialect, "name")
    assert field(from_module, "expression") == field(from_dialect, "expression")
    assert field(from_module, "enforcement") == field(from_dialect, "enforcement")