# hotdocs-criterion: sha256:aa570067db7f27968a60a87a1d82cf09ba9c56966a25dee66aaaa8a1adffa3c0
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    bases = [Path(os.getcwd()) / "gen" / slug]
    gen = next(
        (p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is not None:
        bases.append(gen / slug)
    for base in bases:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    return None, module_name


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    try:
        return load_module(str(path), module_name)
    except Exception:
        return None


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
    default_sql: bool = False
    default_printed: Any = None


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


@pytest.fixture(scope="module")
def types():
    mt = _load_dependency("manifest-types")
    if mt is not None and hasattr(mt, "Node") and hasattr(mt, "Column"):
        return mt.Node, mt.Column
    return _Node, _Column


def _node(Node, database):
    return Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=database,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def _column(Column, nullable, default):
    return Column(
        name="amount",
        type="decimal(10,2)",
        nullable=nullable,
        default=default,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


@pytest.fixture(scope="module")
def setup(types):
    Node, Column = types
    d = dialect_core.BaseDialect()
    o = _node(Node, None)
    od = _node(Node, "wh")
    amt = _column(Column, False, "0")
    amt2 = _column(Column, True, None)
    return d, o, od, amt, amt2


def test_schema_and_relation(setup):
    d, o, od, amt, amt2 = setup
    assert list(d.create_schema("core")) == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert list(d.create_schema("core", "wh")) == ["CREATE SCHEMA IF NOT EXISTS wh.core"]
    assert d.relation(od) == "wh.core.orders"


def test_table_renderers(setup):
    d, o, od, amt, amt2 = setup
    assert list(d.drop_table(o)) == ["DROP TABLE core.orders"]
    assert list(d.rename_table(o, "orders_v2")) == ["ALTER TABLE core.orders RENAME TO orders_v2"]


def test_column_renderers(setup):
    d, o, od, amt, amt2 = setup
    assert list(d.add_column(o, amt)) == [
        "ALTER TABLE core.orders ADD COLUMN amount DECIMAL(10,2) DEFAULT 0 NOT NULL"
    ]
    assert list(d.drop_column(o, "amount")) == ["ALTER TABLE core.orders DROP COLUMN amount"]
    assert list(d.rename_column(o, "amount", "total")) == [
        "ALTER TABLE core.orders RENAME COLUMN amount TO total"
    ]
    assert list(d.alter_column_type(o, amt)) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DATA TYPE DECIMAL(10,2)"
    ]


def test_alter_nullable_and_default(setup):
    d, o, od, amt, amt2 = setup
    prefix = "ALTER TABLE core.orders"
    assert list(d.alter_column_nullable(o, amt)) == [prefix + " ALTER COLUMN amount SET NOT NULL"]
    assert list(d.alter_column_nullable(o, amt2)) == [prefix + " ALTER COLUMN amount DROP NOT NULL"]
    assert list(d.alter_column_default(o, amt)) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"
    ]
    assert list(d.alter_column_default(o, amt2)) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"
    ]


def test_constraints(setup):
    d, o, od, amt, amt2 = setup
    assert d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) == "UNIQUE (a, b)"
    assert list(d.drop_constraint(o, "unique", "uq")) == [
        "ALTER TABLE core.orders DROP CONSTRAINT uq"
    ]


def test_queries(setup):
    d, o, od, amt, amt2 = setup
    assert d.count_query("SELECT 1") == "SELECT COUNT(*) AS dmt_count FROM (SELECT 1) dmt_c"
    assert d.limit_query("SELECT 1", 5) == "SELECT * FROM (SELECT 1) dmt_s LIMIT 5"


def test_validate_physical(setup):
    d, o, od, amt, amt2 = setup
    assert list(d.validate_physical({})) == []
    assert list(d.validate_physical({"cluster_by": ["a"], "sort": 1})) == [
        "unknown physical option cluster_by",
        "unknown physical option sort",
    ]


def test_defaults(setup):
    d, o, od, amt, amt2 = setup
    assert d.render_default("current_timestamp") == "CURRENT_TIMESTAMP"
    assert d.render_default("false") == "FALSE"
    assert d.render_default("42") == "42"
    assert d.normalize_default("('x'::varchar)") == "'x'"
    assert d.normalize_default("(0)") == "0"
    assert d.normalize_default("CURRENT_DATE") == "current_date"
    assert d.normalize_default(None) is None


def test_mode_suffix(setup):
    d, o, od, amt, amt2 = setup
    assert d.mode_suffix("unique", "native") == ""
    assert d.mode_suffix("unique", "informational") == " NOT ENFORCED"