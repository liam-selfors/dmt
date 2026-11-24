# hotdocs-criterion: sha256:e9ea6efd771f89f0c68d2f8eabc0f872c667e0b71b55e7a881f261ed81a6be1b
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path
from typing import Any, Optional

import pytest
import sqlglot

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_roots():
    roots = []
    here = Path(dialect_tsql.__file__).resolve()
    for p in [here] + list(here.parents):
        roots.append(p)
    cwd = Path.cwd().resolve()
    for p in [cwd] + list(cwd.parents):
        roots.append(p)
    return roots


def _find_dep_path(slug):
    module_name = slug.replace("-", "_")
    seen = set()
    for p in _candidate_roots():
        for base in (p / slug if p.name == "gen" else None, p / "gen" / slug):
            if base is None:
                continue
            key = str(base)
            if key in seen:
                continue
            seen.add(key)
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


@dataclasses.dataclass
class _Column:
    name: str = None
    type: str = None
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
class _Node:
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


def _types():
    path = _find_dep_path("manifest-types")
    if path is None:
        return _Column, _Node
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing.Column, existing.Node
        except Exception:
            pass
    mt = load_module(str(path), "manifest_types")
    return mt.Column, mt.Node


def _column(Column, name, type_, nullable, description):
    return Column(
        name=name,
        type=type_,
        nullable=nullable,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


@pytest.fixture
def setup():
    Column, Node = _types()
    a = _column(Column, "amount", "decimal(10,2)", False, "Total")
    a2 = _column(Column, "amount", "decimal(12,2)", True, "")
    o = Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="it's",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[a],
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
    s = dialect_tsql.dialect("sqlserver")
    y = dialect_tsql.dialect("synapse")
    return s, y, o, a, a2


def ARGS(v):
    return (
        "@name = N'MS_Description', @value = N'" + v + "', "
        "@level0type = N'SCHEMA', @level0name = N'core', "
        "@level1type = N'TABLE', @level1name = N'orders'"
    )


def _assert_parses(stmt):
    parsed = sqlglot.parse(stmt, read="tsql")
    assert parsed is not None
    assert any(p is not None for p in parsed), stmt


def test_ac_tsql_011_renderers(setup):
    s, y, o, a, a2 = setup
    statements = []

    expected_alter = ["ALTER TABLE core.orders ALTER COLUMN amount DECIMAL(12,2) NULL"]
    got = list(s.alter_column_nullable(o, a2))
    assert got == expected_alter
    statements += got
    got = list(s.alter_column_type(o, a2, old=a))
    assert got == expected_alter
    statements += got

    got = list(s.rename_table(o, "orders_v2"))
    assert got == ["EXEC sp_rename 'core.orders', 'orders_v2'"]
    statements += got
    got = list(y.rename_table(o, "orders_v2"))
    assert got == ["RENAME OBJECT core.orders TO orders_v2"]
    statements += got

    got = list(s.rename_column(o, "amount", "total"))
    assert got == ["EXEC sp_rename 'core.orders.amount', 'total', 'COLUMN'"]
    statements += got

    expected_ct = (
        "IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = "
        "OBJECT_ID('core.orders') AND minor_id = 0 AND name = N'MS_Description') "
        "BEGIN EXEC sp_updateextendedproperty " + ARGS("it''s") + " END "
        "ELSE BEGIN EXEC sp_addextendedproperty " + ARGS("it''s") + " END"
    )
    got = list(s.comment_table(o))
    assert got == [expected_ct]
    statements += got

    col_args = ARGS("Total") + ", @level2type = N'COLUMN', @level2name = N'amount'"
    expected_cc = (
        "IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = "
        "OBJECT_ID('core.orders') AND minor_id = COLUMNPROPERTY(OBJECT_ID('core.orders'), "
        "'amount', 'ColumnId') AND name = N'MS_Description') "
        "BEGIN EXEC sp_updateextendedproperty " + col_args + " END "
        "ELSE BEGIN EXEC sp_addextendedproperty " + col_args + " END"
    )
    got = list(s.comment_column(o, a))
    assert got == [expected_cc]
    statements += got

    lq = s.limit_query("SELECT 1", 5)
    assert lq == "SELECT TOP 5 * FROM (SELECT 1) dmt_s"
    statements.append(lq)

    got = list(s.grant(o, {"privilege": "all", "to": ["a]b"]}))
    assert got == ["GRANT SELECT, INSERT, UPDATE, DELETE ON core.orders TO [a]]b]"]
    statements += got
    got = list(s.grant(o, {"privilege": "select", "to": ["bi"]}))
    assert got == ["GRANT SELECT ON core.orders TO [bi]"]
    statements += got

    for stmt in statements:
        _assert_parses(stmt)