# hotdocs-criterion: sha256:69e841294aca639c65c3cbbf2499e05c7a85194bf5832e878fbfea00200a4a2f
"""AC-DCORE-012: BaseDialect renderers for rebuild, create, constraints, indexes and grants."""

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


# Local stand-ins with the documented manifest-types field shapes, used only
# when the real manifest-types module cannot be located.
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


class _Fallback:
    Node = _Node
    Column = _Column
    KeyConstraint = _KeyConstraint
    Index = _Index


_MT = []


def _types():
    if _MT:
        return _MT[0]
    found = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and all(
        hasattr(existing, n) for n in ("Node", "Column", "KeyConstraint", "Index")
    ):
        found = existing
    if found is None:
        try:
            here = Path(dialect_core.__file__).resolve()
            gens = [p for p in here.parents if p.name == "gen"]
            roots = []
            for g in gens:
                roots.append(g.parent / "gen")
                roots.append(g)
            roots.append(Path.cwd() / "gen")
            for root in roots:
                base = root / "manifest-types"
                for c in (base / "manifest_types.py", base / "manifest_types" / "__init__.py"):
                    if c.is_file():
                        found = load_module(str(c), "manifest_types")
                        break
                if found is not None:
                    break
        except Exception:
            found = None
    if found is None:
        found = _Fallback
    _MT.append(found)
    return found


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


def _node(columns, primary_key=None, indexes=None):
    mt = _types()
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
        original_file_path="models/orders.yml",
    )


def _o():
    mt = _types()
    return _node(
        [
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="legacy", type="string(10)"),
        ]
    )


def _nw(with_index=False):
    mt = _types()
    indexes = []
    if with_index:
        indexes.append(mt.Index(name="ix_amount", columns=["amount"], unique=False))
    return _node(
        [
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        indexes=indexes,
    )


def test_rebuild_table():
    d = dialect_core.BaseDialect()
    assert list(d.rebuild_table(_o(), _nw(), {"pk_orders": "native"})) == REBUILD


def test_rebuild_table_with_index():
    d = dialect_core.BaseDialect()
    result = d.rebuild_table(_o(), _nw(True), {"pk_orders": "native"})
    assert list(result) == REBUILD + ["CREATE INDEX ix_amount ON core.orders (amount)"]


def test_create_table_without_indexes():
    d = dialect_core.BaseDialect()
    result = d.create_table(_nw(True), {"pk_orders": "native"}, indexes=False)
    expected = CREATE_NW.replace("core.orders__dmt_new", "core.orders")
    assert list(result) == [expected]


def test_add_constraint_informational():
    d = dialect_core.BaseDialect()
    k = {"name": "uq_o", "columns": ["id"]}
    assert list(d.add_constraint(_o(), "unique", k, "informational")) == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index():
    d = dialect_core.BaseDialect()
    i = {"name": "ix_o", "columns": ["id", "legacy"], "unique": False}
    assert list(d.create_index(_o(), i)) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    u = {"name": "ix_o", "columns": ["id"], "unique": True}
    assert list(d.create_index(_o(), u)) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index():
    d = dialect_core.BaseDialect()
    assert list(d.drop_index(_o(), "ix_o")) == ["DROP INDEX core.ix_o"]


def test_grant_and_revoke():
    d = dialect_core.BaseDialect()
    assert list(d.grant(_o(), {"privilege": "select", "to": ["analyst", "bi"]})) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]
    assert list(d.grant(_o(), {"privilege": "all", "to": ["admin"]})) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]
    assert list(d.revoke(_o(), {"privilege": "select", "to": ["bi"]})) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]