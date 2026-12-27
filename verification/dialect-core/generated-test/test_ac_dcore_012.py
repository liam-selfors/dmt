# hotdocs-criterion: sha256:8aa78b5c95d4f3b2287258f97e4c70e230ba625a06bea039b6c68a7372db026a
import importlib.util
import sys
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                roots.append(p)
    except Exception:
        pass
    for start in (Path.cwd().resolve(), Path(__file__).resolve()):
        for p in [start] + list(start.parents):
            if (p / "gen").is_dir():
                roots.append(p / "gen")
    out = []
    for g in roots:
        flat = g / slug / (module_name + ".py")
        pkg = g / slug / module_name / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


def _load_manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        return existing
    for path in _candidate_paths("manifest-types"):
        try:
            mod = load_module(path, "manifest_types")
            if hasattr(mod, "Node"):
                return mod
        except Exception:
            continue
    return None


@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Optional[list] = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Optional[str] = None
    default_sql: bool = False
    default_printed: Optional[str] = None


@dataclass
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    enforcement: str = "auto"


@dataclass
class _Index:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    unique: bool = False
    postgres: Any = None


@dataclass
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


class _Types:
    pass


def _types():
    mt = _load_manifest_types()
    t = _Types()
    if mt is not None:
        t.Node = mt.Node
        t.Column = mt.Column
        t.KeyConstraint = mt.KeyConstraint
        t.Index = mt.Index
    else:
        t.Node = _Node
        t.Column = _Column
        t.KeyConstraint = _KeyConstraint
        t.Index = _Index
    return t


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


def _o(mt):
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


def _nw(mt):
    return _node(
        mt,
        _nw_columns(mt),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
    )


def _nwi(mt):
    return _node(
        mt,
        _nw_columns(mt),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        indexes=[mt.Index(name="ix_amount", columns=["amount"], unique=False)],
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


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


def _check(result, expected):
    assert isinstance(result, list)
    assert result == expected


def test_rebuild_table(d, mt):
    _check(d.rebuild_table(_o(mt), _nw(mt), {"pk_orders": "native"}), REBUILD)


def test_rebuild_table_with_index(d, mt):
    _check(
        d.rebuild_table(_o(mt), _nwi(mt), {"pk_orders": "native"}),
        REBUILD + ["CREATE INDEX ix_amount ON core.orders (amount)"],
    )


def test_create_table_without_indexes(d, mt):
    _check(
        d.create_table(_nwi(mt), {"pk_orders": "native"}, indexes=False),
        [
            "CREATE TABLE core.orders (\n"
            "  id INTEGER NOT NULL,\n"
            "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
            "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
            ")"
        ],
    )


def test_add_constraint_informational(d, mt):
    _check(
        d.add_constraint(_o(mt), "unique", {"name": "uq_o", "columns": ["id"]}, "informational"),
        ["ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"],
    )


def test_create_index(d, mt):
    _check(
        d.create_index(_o(mt), {"name": "ix_o", "columns": ["id", "legacy"], "unique": False}),
        ["CREATE INDEX ix_o ON core.orders (id, legacy)"],
    )
    _check(
        d.create_index(_o(mt), {"name": "ix_o", "columns": ["id"], "unique": True}),
        ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"],
    )


def test_drop_index(d, mt):
    _check(d.drop_index(_o(mt), "ix_o"), ["DROP INDEX core.ix_o"])


def test_grant_select(d, mt):
    _check(
        d.grant(_o(mt), {"privilege": "select", "to": ["analyst", "bi"]}),
        [
            "GRANT SELECT ON TABLE core.orders TO analyst",
            "GRANT SELECT ON TABLE core.orders TO bi",
        ],
    )


def test_grant_all(d, mt):
    _check(
        d.grant(_o(mt), {"privilege": "all", "to": ["admin"]}),
        ["GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"],
    )


def test_revoke(d, mt):
    _check(
        d.revoke(_o(mt), {"privilege": "select", "to": ["bi"]}),
        ["REVOKE SELECT ON TABLE core.orders FROM bi"],
    )