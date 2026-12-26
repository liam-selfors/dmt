# hotdocs-criterion: sha256:1eea9a7a511b7257000c7cf40ba54fd0eacbd867f4bafa60993f8fcae2fd3f18
"""AC-DCORE-012: BaseDialect renderers for rebuild, constraints, indexes and grants."""

import dataclasses
import importlib.util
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


# ---------------------------------------------------------------------------
# Local stand-ins, used only when the real manifest-types cannot be located.
# They mirror the documented dataclasses field for field, in order.
# ---------------------------------------------------------------------------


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


_FALLBACK = types.SimpleNamespace(
    Column=_Column, KeyConstraint=_KeyConstraint, Index=_Index, Node=_Node
)


def _has_types(mod):
    return all(hasattr(mod, n) for n in ("Node", "Column", "KeyConstraint", "Index"))


def _candidate_paths():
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
    seen = set()
    for start in starts:
        for p in start.parents:
            gens = [p] if p.name == "gen" else []
            gens.append(p / "gen")
            for g in gens:
                base = g / "manifest-types"
                for cand in (base / "manifest_types.py", base / "manifest_types" / "__init__.py"):
                    key = str(cand)
                    if key in seen:
                        continue
                    seen.add(key)
                    if cand.is_file():
                        yield cand


_MT = None


def _mt():
    global _MT
    if _MT is not None:
        return _MT
    # 1. A module the component already loaded (shared classes).
    for value in list(vars(dialect_core).values()):
        if isinstance(value, types.ModuleType) and _has_types(value):
            _MT = value
            return _MT
    existing = sys.modules.get("manifest_types")
    if existing is not None and _has_types(existing):
        _MT = existing
        return _MT
    # 2. Load from disk.
    for cand in _candidate_paths():
        try:
            mod = load_module(str(cand), "manifest_types")
        except Exception:
            sys.modules.pop("manifest_types", None)
            continue
        if _has_types(mod):
            _MT = mod
            return _MT
    # 3. Documented-shape stand-ins.
    _MT = _FALLBACK
    return _MT


def _node(columns, primary_key=None, indexes=None):
    mt = _mt()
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
        original_file_path="models/orders.yml",
    )


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o():
    mt = _mt()
    return _node(
        [
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="legacy", type="string(10)"),
        ]
    )


def _nw_columns():
    mt = _mt()
    return [
        mt.Column(name="id", type="integer", nullable=False),
        mt.Column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
    ]


@pytest.fixture
def nw():
    mt = _mt()
    return _node(
        _nw_columns(),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
    )


@pytest.fixture
def nwi():
    mt = _mt()
    return _node(
        _nw_columns(),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        indexes=[mt.Index(name="ix_amount", columns=["amount"])],
    )


REBUILD = [
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")",
    "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
    "DROP TABLE core.orders",
    "ALTER TABLE core.orders__dmt_new RENAME TO orders",
]


def test_rebuild_table(d, o, nw):
    assert list(d.rebuild_table(o, nw, {"pk_orders": "native"})) == REBUILD


def test_rebuild_table_with_index(d, o, nwi):
    assert list(d.rebuild_table(o, nwi, {"pk_orders": "native"})) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(d, nwi):
    assert list(d.create_table(nwi, {"pk_orders": "native"}, indexes=False)) == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")"
    ]


def test_add_constraint_informational(d, o):
    assert list(
        d.add_constraint(o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational")
    ) == ["ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"]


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