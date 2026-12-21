# hotdocs-criterion: sha256:1993d8ca9b5f0c636b797871d8d7742373dc2094a2f06360cbae0f74176df13f
"""AC-DCORE-017: BaseDialect rebuild_table, normalize_default, logical_type
and create_table with None list fields (covers R-DCORE-005)."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path
from typing import Any, Optional

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# Local stand-ins with the documented fields, used only when the real
# manifest-types module cannot be located.
@dataclasses.dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Any = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: Any = None


@dataclasses.dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Any = None
    schema: Optional[str] = None
    source_name: Any = None
    description: str = ""
    subject_area: Any = None
    tags: list = dataclasses.field(default_factory=list)
    owner: Any = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: Any = None
    original_file_path: Any = None


_MT_CACHE = {}


def _find_manifest_types_path():
    here = Path(dialect_core.__file__).resolve()
    for parent in here.parents:
        for base in (parent / "manifest-types", parent / "gen" / "manifest-types"):
            flat = base / "manifest_types.py"
            if flat.is_file():
                return flat
            pkg = base / "manifest_types" / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _types():
    """Return (Node, Column) classes."""
    if "types" in _MT_CACHE:
        return _MT_CACHE["types"]
    result = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        result = (existing.Node, existing.Column)
    if result is None:
        try:
            path = _find_manifest_types_path()
            if path is not None:
                mod = load_module(str(path), "manifest_types")
                result = (mod.Node, mod.Column)
        except Exception:
            result = None
    if result is None:
        result = (_Node, _Column)
    _MT_CACHE["types"] = result
    return result


def make_o():
    Node, Column = _types()
    return Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[Column(name="id", type="integer", nullable=False)],
        primary_key=None,
    )


def make_nw():
    Node, Column = _types()
    return Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            Column(name="id", type="integer", nullable=False),
            Column(
                name="status",
                type="string(10)",
                nullable=True,
                accepted_values=["new", "done"],
            ),
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        grants=[],
    )


def test_rebuild_table_native_accepted_values_check():
    d = dialect_core.BaseDialect()
    o, nw = make_o(), make_nw()
    result = d.rebuild_table(o, nw, {"ck_orders_status_values": "native"})
    assert isinstance(result, list)
    assert result[0] == (
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10),\n"
        "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n"
        ")"
    )


def test_rebuild_table_test_mode_has_no_check():
    d = dialect_core.BaseDialect()
    o, nw = make_o(), make_nw()
    result = d.rebuild_table(o, nw, {"ck_orders_status_values": "test"})
    assert isinstance(result, list)
    assert result
    for stmt in result:
        assert "CHECK" not in stmt


def test_normalize_default():
    d = dialect_core.BaseDialect()
    inputs = [
        "nextval('s'::regclass)",
        "f(1, '1,1'::text)",
        "'x'::character varying(10)",
        "( 0 )",
        "(1 + 2) * (3 + 4)",
        "(CURRENT_DATE)",
    ]
    expected = [
        "nextval('s'::regclass)",
        "f(1, '1,1'::text)",
        "'x'",
        "0",
        "(1 + 2) * (3 + 4)",
        "current_date",
    ]
    assert [d.normalize_default(raw) for raw in inputs] == expected


def test_logical_type_fallbacks():
    d = dialect_core.BaseDialect()
    assert d.logical_type("DOUBLE PRECISION") == "float64"
    assert d.logical_type("TIMESTAMP WITH TIME ZONE") == "timestamp_tz"


def test_create_table_with_none_list_fields():
    d = dialect_core.BaseDialect()
    nw = make_nw()
    nw.unique_keys = None
    nw.foreign_keys = None
    nw.checks = None
    nw.indexes = None
    nw.grants = None
    result = d.create_table(nw, {})
    assert isinstance(result, list)
    assert result == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10)\n"
        ")"
    ]