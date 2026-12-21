# hotdocs-criterion: sha256:63796940bc806708244c6ff29752c4473bd0c74dda23f6bfe2fd19f03d56d4a1
"""AC-DCORE-012: BaseDialect renderers (rebuild_table, create_table without
indexes, add_constraint informational, create/drop index, grant, revoke)."""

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


def _candidate_bases(slug):
    seen = []
    starts = [Path(os.getcwd()).resolve()]
    try:
        starts.append(Path(dialect_core.__file__).resolve().parent)
    except Exception:
        pass
    for start in starts:
        for p in [start] + list(start.parents):
            for base in (p / "gen" / slug, p / slug if p.name == "gen" else None):
                if base is not None and base not in seen:
                    seen.append(base)
    return seen


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    path = None
    for base in _candidate_bases(slug):
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


# Local stand-ins mirroring manifest-types' documented dataclasses, used only
# when the real manifest-types module cannot be located.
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


class _Types:
    Column = _Column
    KeyConstraint = _KeyConstraint
    Index = _Index
    Node = _Node


@pytest.fixture(scope="module")
def mt():
    module = _load_dependency("manifest-types")
    if module is None or not all(
        hasattr(module, n) for n in ("Node", "Column", "KeyConstraint", "Index")
    ):
        return _Types
    return module


def _node(mt, columns, primary_key=None, indexes=None):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=list(indexes or []),
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


@pytest.fixture(scope="module")
def nodes(mt):
    o = _node(
        mt,
        [
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="legacy", type="string(10)"),
        ],
    )

    def new_columns():
        return [
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
        ]

    nw = _node(
        mt,
        new_columns(),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
    )
    nwi = _node(
        mt,
        new_columns(),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        indexes=[mt.Index(name="ix_amount", columns=["amount"], unique=False)],
    )
    return o, nw, nwi


CREATE_TMP = (
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)

REBUILD = [
    CREATE_TMP,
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


def test_rebuild_table_without_indexes(nodes):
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
    assert list(d.create_table(nwi, {"pk_orders": "native"}, indexes=False)) == [
        CREATE_NWI
    ]


def test_add_constraint_informational(nodes):
    o, _, _ = nodes
    d = dialect_core.BaseDialect()
    result = d.add_constraint(
        o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational"
    )
    assert list(result) == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index(nodes):
    o, _, _ = nodes
    d = dialect_core.BaseDialect()
    assert list(
        d.create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False})
    ) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    assert list(
        d.create_index(o, {"name": "ix_o", "columns": ["id"], "unique": True})
    ) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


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