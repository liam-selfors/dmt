# hotdocs-criterion: sha256:fb9ddd6cbb5e4f92e7e54f5275544a4f7f2ec387cb1db0001fce8599bc8b84f9
import dataclasses
import importlib.util
import os
import sys
import types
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


def _looks_like_manifest_types(mod):
    return (
        isinstance(mod, types.ModuleType)
        and all(hasattr(mod, n) for n in ("Node", "Column", "KeyConstraint", "Index"))
    )


def _candidate_paths():
    starts = [Path(dialect_core.__file__).resolve(), Path(os.getcwd()).resolve()]
    seen = set()
    for start in starts:
        for p in [start] + list(start.parents):
            for base in (p / "gen" / "manifest-types", p / "manifest-types"):
                if base in seen:
                    continue
                seen.add(base)
                flat = base / "manifest_types.py"
                pkg = base / "manifest_types" / "__init__.py"
                if flat.is_file():
                    yield flat
                elif pkg.is_file():
                    yield pkg


def _local_types():
    @dataclasses.dataclass
    class Column:
        name: str = None
        type: str = None
        nullable: bool = True
        default: Optional[str] = None
        identity: bool = False
        description: str = ""
        classification: Optional[str] = None
        tags: list = dataclasses.field(default_factory=list)
        accepted_values: Optional[list] = None
        meta: dict = dataclasses.field(default_factory=dict)
        renamed_from: Optional[str] = None
        default_sql: bool = False

    @dataclasses.dataclass
    class KeyConstraint:
        name: str = None
        columns: list = dataclasses.field(default_factory=list)
        enforcement: str = "auto"

    @dataclasses.dataclass
    class Index:
        name: str = None
        columns: list = dataclasses.field(default_factory=list)
        unique: bool = False

    @dataclasses.dataclass
    class Node:
        unique_id: str = None
        resource_type: str = None
        package: str = None
        name: str = None
        database: Optional[str] = None
        schema: str = None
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

    return types.SimpleNamespace(Column=Column, KeyConstraint=KeyConstraint, Index=Index, Node=Node)


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if _looks_like_manifest_types(existing):
        return existing
    for value in vars(dialect_core).values():
        if _looks_like_manifest_types(value):
            return value
    for mod in list(sys.modules.values()):
        if _looks_like_manifest_types(mod) and "manifest" in getattr(mod, "__name__", ""):
            return mod
    for path in _candidate_paths():
        return load_module(str(path), "manifest_types")
    return _local_types()


@pytest.fixture(scope="module")
def nodes():
    mt = _manifest_types()
    o = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="legacy", type="string(10)"),
        ],
    )

    def make_nw(with_index):
        indexes = []
        if with_index:
            indexes = [mt.Index(name="ix_amount", columns=["amount"], unique=False)]
        return mt.Node(
            unique_id="entity.shop.orders",
            resource_type="entity",
            package="shop",
            name="orders",
            schema="core",
            columns=[
                mt.Column(name="id", type="integer", nullable=False),
                mt.Column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
            ],
            primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
            indexes=indexes,
        )

    return o, make_nw(False), make_nw(True)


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


def test_rebuild_table_without_index(nodes):
    o, nw, _ = nodes
    d = dialect_core.BaseDialect()
    assert list(d.rebuild_table(o, nw, {"pk_orders": "native"})) == REBUILD


def test_rebuild_table_with_index(nodes):
    o, _, nwi = nodes
    d = dialect_core.BaseDialect()
    assert list(d.rebuild_table(o, nwi, {"pk_orders": "native"})) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(nodes):
    _, _, nwi = nodes
    d = dialect_core.BaseDialect()
    expected = [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")"
    ]
    assert list(d.create_table(nwi, {"pk_orders": "native"}, indexes=False)) == expected


def test_add_constraint_informational(nodes):
    o, _, _ = nodes
    d = dialect_core.BaseDialect()
    assert list(d.add_constraint(o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational")) == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index(nodes):
    o, _, _ = nodes
    d = dialect_core.BaseDialect()
    assert list(d.create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False})) == [
        "CREATE INDEX ix_o ON core.orders (id, legacy)"
    ]
    assert list(d.create_index(o, {"name": "ix_o", "columns": ["id"], "unique": True})) == [
        "CREATE UNIQUE INDEX ix_o ON core.orders (id)"
    ]


def test_drop_index(nodes):
    o, _, _ = nodes
    d = dialect_core.BaseDialect()
    assert list(d.drop_index(o, "ix_o")) == ["DROP INDEX core.ix_o"]


def test_grant_and_revoke(nodes):
    o, _, _ = nodes
    d = dialect_core.BaseDialect()
    assert list(d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]})) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]
    assert list(d.grant(o, {"privilege": "all", "to": ["admin"]})) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]
    assert list(d.revoke(o, {"privilege": "select", "to": ["bi"]})) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]