# hotdocs-criterion: sha256:b7bfeee4155e3f9f9241386ca6a020966ddcaf0cad87aade16bbe885b0d67898
"""AC-TSQL-011 (covers R-TSQL-003): T-SQL renderer overrides."""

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


def _candidate_gen_dirs():
    seen = []
    starts = [Path(dialect_tsql.__file__).resolve(), Path(os.getcwd()).resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _find_dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _find_dependency_path(slug)
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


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
def objs():
    mt = _load_dependency("manifest-types")
    Column = getattr(mt, "Column", _Column) if mt is not None else _Column
    Node = getattr(mt, "Node", _Node) if mt is not None else _Node
    a = Column(
        name="amount", type="decimal(10,2)", nullable=False, description="Total"
    )
    a2 = Column(name="amount", type="decimal(12,2)", nullable=True)
    o = Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="it's",
        columns=[a],
        original_file_path="models/orders.yml",
    )
    return o, a, a2


def ARGS(v):
    return (
        "@name = N'MS_Description', @value = N'" + v + "', "
        "@level0type = N'SCHEMA', @level0name = N'core', "
        "@level1type = N'TABLE', @level1name = N'orders'"
    )


def _expected():
    table_args = ARGS("it''s")
    col_args = ARGS("Total") + ", @level2type = N'COLUMN', @level2name = N'amount'"
    comment_table = (
        "IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = "
        "OBJECT_ID('core.orders') AND minor_id = 0 AND name = N'MS_Description') "
        "BEGIN EXEC sp_updateextendedproperty " + table_args + " END "
        "ELSE BEGIN EXEC sp_addextendedproperty " + table_args + " END"
    )
    comment_column = (
        "IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = "
        "OBJECT_ID('core.orders') AND minor_id = COLUMNPROPERTY(OBJECT_ID("
        "'core.orders'), 'amount', 'ColumnId') AND name = N'MS_Description') "
        "BEGIN EXEC sp_updateextendedproperty " + col_args + " END "
        "ELSE BEGIN EXEC sp_addextendedproperty " + col_args + " END"
    )
    return comment_table, comment_column


def _render_all(objs):
    o, a, a2 = objs
    s = dialect_tsql.dialect("sqlserver")
    y = dialect_tsql.dialect("synapse")
    return {
        "alter_column_nullable": s.alter_column_nullable(o, a2),
        "alter_column_type": s.alter_column_type(o, a2, old=a),
        "rename_table_s": s.rename_table(o, "orders_v2"),
        "rename_table_y": y.rename_table(o, "orders_v2"),
        "rename_column": s.rename_column(o, "amount", "total"),
        "comment_table": s.comment_table(o),
        "comment_column": s.comment_column(o, a),
        "limit_query": s.limit_query("SELECT 1", 5),
        "grant_all": s.grant(o, {"privilege": "all", "to": ["a]b"]}),
        "grant_select": s.grant(o, {"privilege": "select", "to": ["bi"]}),
    }


def test_alter_column_renderers(objs):
    r = _render_all(objs)
    expected = ["ALTER TABLE core.orders ALTER COLUMN amount DECIMAL(12,2) NULL"]
    assert list(r["alter_column_nullable"]) == expected
    assert list(r["alter_column_type"]) == expected


def test_rename_renderers(objs):
    r = _render_all(objs)
    assert list(r["rename_table_s"]) == ["EXEC sp_rename 'core.orders', 'orders_v2'"]
    assert list(r["rename_table_y"]) == ["RENAME OBJECT core.orders TO orders_v2"]
    assert list(r["rename_column"]) == [
        "EXEC sp_rename 'core.orders.amount', 'total', 'COLUMN'"
    ]


def test_comment_renderers(objs):
    r = _render_all(objs)
    comment_table, comment_column = _expected()
    assert list(r["comment_table"]) == [comment_table]
    assert list(r["comment_column"]) == [comment_column]


def test_limit_query(objs):
    r = _render_all(objs)
    assert r["limit_query"] == "SELECT TOP 5 * FROM (SELECT 1) dmt_s"


def test_grant_always_brackets_role(objs):
    r = _render_all(objs)
    assert list(r["grant_all"]) == [
        "GRANT SELECT, INSERT, UPDATE, DELETE ON core.orders TO [a]]b]"
    ]
    assert list(r["grant_select"]) == ["GRANT SELECT ON core.orders TO [bi]"]


def test_every_statement_parses_as_tsql(objs):
    r = _render_all(objs)
    statements = []
    for key, value in r.items():
        if isinstance(value, str):
            statements.append(value)
        else:
            statements.extend(value)
    assert statements
    for stmt in statements:
        parsed = sqlglot.parse(stmt, read="tsql")
        assert parsed, stmt
        assert all(p is not None for p in parsed), stmt