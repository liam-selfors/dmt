# hotdocs-criterion: sha256:09010b1a2dab224b3436c23e54d8b2d37d90109c0ceeaae555c1a6fbd90ffdd6
"""AC-DCORE-012: BaseDialect renderers (rebuild_table, create_table without
indexes, add_constraint informational, create_index, drop_index, grant,
revoke) return exactly the documented statement lists."""

import dataclasses
import importlib.util
import os
import sys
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


# Local stand-ins with the documented fields of manifest-types, used only
# when the real module cannot be located.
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
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    enforcement: str = "auto"


@dataclasses.dataclass
class _Index:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    unique: bool = False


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


class _Fallback:
    Column = _Column
    KeyConstraint = _KeyConstraint
    Index = _Index
    Node = _Node


def _find_manifest_types_path():
    here = Path(dialect_core.__file__).resolve()
    for parent in here.parents:
        candidates = []
        if parent.name == "gen":
            candidates.append(parent / "manifest-types")
        candidates.append(parent / "gen" / "manifest-types")
        for base in candidates:
            flat = base / "manifest_types.py"
            if flat.is_file():
                return flat
            pkg = base / "manifest_types" / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and all(
        hasattr(existing, n) for n in ("Node", "Column", "KeyConstraint", "Index")
    ):
        return existing
    try:
        path = _find_manifest_types_path()
        if path is not None:
            return load_module(str(path), "manifest_types")
    except Exception:
        pass
    return _Fallback


CREATE_NW = (
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)

REBUILD = [
    CREATE_NW,
    "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
    "DROP TABLE core.orders",
    "ALTER TABLE core.orders__dmt_new RENAME TO orders",
]

CREATE_NWI = (
    "CREATE TABLE core.orders (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)


@pytest.fixture
def mt():
    return _types()


def _node(mt, columns, primary_key=None, indexes=None):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=columns,
        primary_key=primary_key,
        indexes=list(indexes or []),
    )


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o(mt):
    return _node(
        mt,
        [
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="legacy", type="string(10)"),
        ],
    )


def _nw_columns(mt):
    return [
        mt.Column(name="id", type="integer", nullable=False),
        mt.Column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
    ]


@pytest.fixture
def nw(mt):
    return _node(
        mt,
        _nw_columns(mt),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
    )


@pytest.fixture
def nwi(mt):
    return _node(
        mt,
        _nw_columns(mt),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        indexes=[mt.Index(name="ix_amount", columns=["amount"])],
    )


def test_rebuild_table(d, o, nw):
    assert list(d.rebuild_table(o, nw, {"pk_orders": "native"})) == REBUILD


def test_rebuild_table_with_index(d, o, nwi):
    assert list(d.rebuild_table(o, nwi, {"pk_orders": "native"})) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(d, nwi):
    assert list(d.create_table(nwi, {"pk_orders": "native"}, indexes=False)) == [
        CREATE_NWI
    ]


def test_add_constraint_informational(d, o):
    result = d.add_constraint(
        o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational"
    )
    assert list(result) == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index(d, o):
    assert list(
        d.create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False})
    ) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    assert list(
        d.create_index(o, {"name": "ix_o", "columns": ["id"], "unique": True})
    ) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index(d, o):
    assert list(d.drop_index(o, "ix_o")) == ["DROP INDEX core.ix_o"]


def test_grant_select(d, o):
    assert list(d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]})) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all(d, o):
    assert list(d.grant(o, {"privilege": "all", "to": ["admin"]})) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]


def test_revoke(d, o):
    assert list(d.revoke(o, {"privilege": "select", "to": ["bi"]})) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]