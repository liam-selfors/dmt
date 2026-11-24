# hotdocs-criterion: sha256:13b75de92299a915a3ab53a9714812167bb15a4583a941ba89ce56442689d76d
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


def _has_types(mod):
    return all(hasattr(mod, n) for n in ("Node", "Column", "KeyConstraint"))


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
    starts.append(Path(os.getcwd()).resolve())
    seen = set()
    for start in starts:
        for p in [start] + list(start.parents):
            dirs = []
            if p.name == "gen":
                dirs.append(p / "manifest-types")
            dirs.append(p / "gen" / "manifest-types")
            for base in dirs:
                for path in (base / "manifest_types.py", base / "manifest_types" / "__init__.py"):
                    key = str(path)
                    if key in seen:
                        continue
                    seen.add(key)
                    if path.is_file():
                        yield path


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and _has_types(existing):
        return existing
    for value in vars(dialect_core).values():
        if isinstance(value, types.ModuleType) and _has_types(value):
            return value
    for path in _candidate_paths():
        try:
            mod = load_module(str(path), "manifest_types")
        except Exception:
            continue
        if _has_types(mod):
            return mod
    return None


# Fallback dataclasses with the documented fields, in documented order.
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


@pytest.fixture(scope="module")
def setup():
    mt = _manifest_types()
    if mt is not None:
        Node, Column, KeyConstraint = mt.Node, mt.Column, mt.KeyConstraint
    else:
        Node, Column, KeyConstraint = _Node, _Column, _KeyConstraint
    o = Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            Column(name="id", type="integer", nullable=False),
            Column(name="legacy", type="string(10)"),
        ],
        original_file_path="models/orders.yml",
    )
    nw = Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            Column(name="id", type="integer", nullable=False),
            Column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
        ],
        primary_key=KeyConstraint(name="pk_orders", columns=["id"]),
        original_file_path="models/orders.yml",
    )
    d = dialect_core.BaseDialect()
    return d, o, nw


def test_rebuild_table(setup):
    d, o, nw = setup
    assert d.rebuild_table(o, nw, {"pk_orders": "native"}) == [
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")",
        "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
        "DROP TABLE core.orders",
        "ALTER TABLE core.orders__dmt_new RENAME TO orders",
    ]


def test_add_constraint_informational(setup):
    d, o, nw = setup
    assert d.add_constraint(o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational") == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index(setup):
    d, o, nw = setup
    assert d.create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False}) == [
        "CREATE INDEX ix_o ON core.orders (id, legacy)"
    ]
    assert d.create_index(o, {"name": "ix_o", "columns": ["id"], "unique": True}) == [
        "CREATE UNIQUE INDEX ix_o ON core.orders (id)"
    ]


def test_drop_index(setup):
    d, o, nw = setup
    assert d.drop_index(o, "ix_o") == ["DROP INDEX core.ix_o"]


def test_grant_select(setup):
    d, o, nw = setup
    assert d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]}) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all(setup):
    d, o, nw = setup
    assert d.grant(o, {"privilege": "all", "to": ["admin"]}) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]


def test_revoke(setup):
    d, o, nw = setup
    assert d.revoke(o, {"privilege": "select", "to": ["bi"]}) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]