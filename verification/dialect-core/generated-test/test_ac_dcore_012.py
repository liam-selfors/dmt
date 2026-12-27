# hotdocs-criterion: sha256:38b57823559a977f510a681411ac58ce223e1b6b6bdc8af5a29b4dfc2e717204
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


# Fallback dataclasses matching manifest-types' documented shapes, used only
# when the real manifest-types module cannot be located.
@dataclasses.dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: Optional[str] = None
    default_sql: bool = False
    default_printed: Optional[str] = None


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
    postgres: Any = None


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


class _FallbackTypes:
    Column = _Column
    KeyConstraint = _KeyConstraint
    Index = _Index
    Node = _Node


def _has_types(mod):
    return all(hasattr(mod, n) for n in ("Node", "Column", "KeyConstraint", "Index"))


_MT = None


def _manifest_types():
    global _MT
    if _MT is not None:
        return _MT
    existing = sys.modules.get("manifest_types")
    if existing is not None and _has_types(existing):
        _MT = existing
        return _MT
    candidates = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p)
    except Exception:
        pass
    candidates.append(Path(os.getcwd()) / "gen")
    for gen in candidates:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            try:
                mod = load_module(str(path), "manifest_types")
                if _has_types(mod):
                    _MT = mod
                    return _MT
            except Exception:
                continue
    _MT = _FallbackTypes
    return _MT


def _node(columns, primary_key=None, indexes=None):
    mt = _manifest_types()
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=list(indexes or []),
        physical={},
        grants=[],
    )


def _o():
    mt = _manifest_types()
    return _node([
        mt.Column(name="id", type="integer", nullable=False, default=None, description=""),
        mt.Column(name="legacy", type="string(10)", nullable=True, default=None, description=""),
    ])


def _nw(with_index=False):
    mt = _manifest_types()
    idx = [mt.Index(name="ix_amount", columns=["amount"], unique=False)] if with_index else []
    return _node(
        [
            mt.Column(name="id", type="integer", nullable=False, default=None, description=""),
            mt.Column(name="amount", type="decimal(10,2)", nullable=False, default="0", description=""),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="auto"),
        indexes=idx,
    )


CREATE_NEW = (
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)

REBUILD = [
    CREATE_NEW,
    "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
    "DROP TABLE core.orders",
    "ALTER TABLE core.orders__dmt_new RENAME TO orders",
]


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


def test_rebuild_table_without_index(d):
    assert list(d.rebuild_table(_o(), _nw(), {"pk_orders": "native"})) == REBUILD


def test_rebuild_table_with_index(d):
    assert list(d.rebuild_table(_o(), _nw(True), {"pk_orders": "native"})) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(d):
    assert list(d.create_table(_nw(True), {"pk_orders": "native"}, indexes=False)) == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")"
    ]


def test_add_constraint_informational(d):
    assert list(d.add_constraint(_o(), "unique", {"name": "uq_o", "columns": ["id"]}, "informational")) == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index(d):
    assert list(d.create_index(_o(), {"name": "ix_o", "columns": ["id", "legacy"], "unique": False})) == [
        "CREATE INDEX ix_o ON core.orders (id, legacy)"
    ]
    assert list(d.create_index(_o(), {"name": "ix_o", "columns": ["id"], "unique": True})) == [
        "CREATE UNIQUE INDEX ix_o ON core.orders (id)"
    ]


def test_drop_index(d):
    assert list(d.drop_index(_o(), "ix_o")) == ["DROP INDEX core.ix_o"]


def test_grant_select(d):
    assert list(d.grant(_o(), {"privilege": "select", "to": ["analyst", "bi"]})) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all(d):
    assert list(d.grant(_o(), {"privilege": "all", "to": ["admin"]})) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]


def test_revoke(d):
    assert list(d.revoke(_o(), {"privilege": "select", "to": ["bi"]})) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]