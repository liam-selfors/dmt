# hotdocs-criterion: sha256:2406c21969497bc12dca285b90ff0d0340a01f14f430c62f5b3a4045cd31676d
"""AC-DCORE-012: BaseDialect renderers return exactly the documented SQL.

Covers: R-DCORE-005
"""
import copy
import dataclasses
import importlib.util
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


def _find_gen_dirs():
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    found = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in found:
                found.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in found:
                found.append(cand)
    return found


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and all(
        hasattr(existing, n) for n in ("Node", "Column", "KeyConstraint", "Index")
    ):
        return existing
    for gen in _find_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        existing_file = (
            getattr(existing, "__file__", None) if existing is not None else None
        )
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
        return load_module(path, module_name)
    return None


# Fallback shapes mirroring manifest-types' documented dataclasses.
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
    Node = _Node
    Column = _Column
    KeyConstraint = _KeyConstraint
    Index = _Index


@pytest.fixture(scope="module")
def mt():
    module = None
    try:
        module = _load_dependency("manifest-types")
    except Exception:
        module = None
    if module is None:
        return _FallbackTypes
    return module


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o(mt):
    return mt.Node(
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


@pytest.fixture
def nw(mt):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(
                name="amount", type="decimal(10,2)", nullable=False, default="0"
            ),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
    )


@pytest.fixture
def nwi(mt, nw):
    node = copy.deepcopy(nw)
    node.indexes = [mt.Index(name="ix_amount", columns=["amount"], unique=False)]
    return node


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


def test_rebuild_table_without_indexes(d, o, nw):
    assert d.rebuild_table(o, nw, {"pk_orders": "native"}) == REBUILD


def test_rebuild_table_with_index(d, o, nwi):
    assert d.rebuild_table(o, nwi, {"pk_orders": "native"}) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(d, nwi):
    expected = (
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")"
    )
    assert d.create_table(nwi, {"pk_orders": "native"}, indexes=False) == [expected]


def test_add_constraint_informational(d, o):
    result = d.add_constraint(
        o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational"
    )
    assert result == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index(d, o):
    assert d.create_index(
        o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False}
    ) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    assert d.create_index(
        o, {"name": "ix_o", "columns": ["id"], "unique": True}
    ) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index(d, o):
    assert d.drop_index(o, "ix_o") == ["DROP INDEX core.ix_o"]


def test_grant_one_statement_per_role(d, o):
    assert d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]}) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all_privileges(d, o):
    assert d.grant(o, {"privilege": "all", "to": ["admin"]}) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]


def test_revoke(d, o):
    assert d.revoke(o, {"privilege": "select", "to": ["bi"]}) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]