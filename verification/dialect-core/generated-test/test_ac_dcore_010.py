# hotdocs-criterion: sha256:a86cfc450653d86a8566d4c4992c0b673cb18b0fc9e25317a8f732cb92858f02
"""AC-DCORE-010: BaseDialect renderers and hooks return exactly the base SQL.

Covers: R-DCORE-005
"""
import importlib.util
import os
import sys
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# --- stand-in shapes, used only when the real manifest-types cannot be found ---


@dataclass
class _FallbackColumn:
    name: Any = None
    type: Any = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Any = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Any = None


@dataclass
class _FallbackNode:
    unique_id: Any = None
    resource_type: Any = None
    package: Any = None
    name: Any = None
    database: Any = None
    schema: Any = None
    source_name: Any = None
    description: str = ""
    subject_area: Any = None
    tags: list = dc_field(default_factory=list)
    owner: Any = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Any = None
    original_file_path: Any = None


def _has_types(module):
    return (
        module is not None
        and hasattr(module, "Node")
        and hasattr(module, "Column")
    )


def _candidate_gen_dirs():
    starts = []
    for raw in (
        getattr(dialect_core, "__file__", None),
        __file__,
        os.getcwd(),
    ):
        if not raw:
            continue
        try:
            starts.append(Path(raw).resolve())
        except OSError:
            continue
    seen = set()
    for start in starts:
        for p in [start] + list(start.parents):
            cands = []
            if p.name == "gen":
                cands.append(p)
            cands.append(p / "gen")
            for c in cands:
                key = str(c)
                if key in seen:
                    continue
                seen.add(key)
                try:
                    if c.is_dir():
                        yield c
                except OSError:
                    continue


def _manifest_types():
    # 1. Let the component load its own dependency, then reuse the shared copy.
    try:
        dialect_core.BaseDialect()
    except Exception:
        pass
    existing = sys.modules.get("manifest_types")
    if _has_types(existing):
        return existing

    # 2. A module (or the classes themselves) reachable from dialect_core.
    if _has_types(dialect_core):
        return dialect_core
    for value in list(vars(dialect_core).values()):
        if isinstance(value, types.ModuleType) and _has_types(value):
            return value

    # 3. A gen/manifest-types directory near the component, the test or cwd.
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            path = flat
        elif pkg.is_file():
            path = pkg
        else:
            continue
        previous = sys.modules.get("manifest_types")
        try:
            module = load_module(str(path), "manifest_types")
        except Exception:
            if previous is not None:
                sys.modules["manifest_types"] = previous
            else:
                sys.modules.pop("manifest_types", None)
            continue
        if _has_types(module):
            return module

    # 4. Stand-ins with the documented fields and defaults.
    return types.SimpleNamespace(Node=_FallbackNode, Column=_FallbackColumn)


@pytest.fixture(scope="module")
def mt():
    return _manifest_types()


@pytest.fixture()
def d():
    return dialect_core.BaseDialect()


@pytest.fixture()
def o(mt):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
    )


@pytest.fixture()
def od(mt):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database="wh",
        schema="core",
    )


@pytest.fixture()
def amt(mt):
    return mt.Column(name="amount", type="decimal(10,2)", nullable=False, default="0")


@pytest.fixture()
def amt2(mt):
    return mt.Column(name="amount", type="decimal(10,2)", nullable=True, default=None)


def test_create_schema(d):
    assert d.create_schema("core") == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert d.create_schema("core", "wh") == ["CREATE SCHEMA IF NOT EXISTS wh.core"]


def test_relation_with_database(d, od):
    assert d.relation(od) == "wh.core.orders"


def test_drop_table(d, o):
    assert d.drop_table(o) == ["DROP TABLE core.orders"]


def test_rename_table(d, o):
    assert d.rename_table(o, "orders_v2") == [
        "ALTER TABLE core.orders RENAME TO orders_v2"
    ]


def test_add_column(d, o, amt):
    assert d.add_column(o, amt) == [
        "ALTER TABLE core.orders ADD COLUMN amount DECIMAL(10,2) DEFAULT 0 NOT NULL"
    ]


def test_drop_column(d, o):
    assert d.drop_column(o, "amount") == ["ALTER TABLE core.orders DROP COLUMN amount"]


def test_rename_column(d, o):
    assert d.rename_column(o, "amount", "total") == [
        "ALTER TABLE core.orders RENAME COLUMN amount TO total"
    ]


def test_alter_column_type(d, o, amt):
    assert d.alter_column_type(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DATA TYPE DECIMAL(10,2)"
    ]


def test_alter_column_nullable(d, o, amt, amt2):
    assert d.alter_column_nullable(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET NOT NULL"
    ]
    assert d.alter_column_nullable(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP NOT NULL"
    ]


def test_alter_column_default(d, o, amt, amt2):
    assert d.alter_column_default(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"
    ]
    assert d.alter_column_default(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"
    ]


def test_constraint_body_unique(d):
    assert (
        d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]})
        == "UNIQUE (a, b)"
    )


def test_drop_constraint(d, o):
    assert d.drop_constraint(o, "unique", "uq") == [
        "ALTER TABLE core.orders DROP CONSTRAINT uq"
    ]


def test_count_and_limit_query(d):
    assert (
        d.count_query("SELECT 1")
        == "SELECT COUNT(*) AS dmt_count FROM (SELECT 1) dmt_c"
    )
    assert d.limit_query("SELECT 1", 5) == "SELECT * FROM (SELECT 1) dmt_s LIMIT 5"


def test_validate_physical(d):
    assert d.validate_physical({}) == []
    assert d.validate_physical({"cluster_by": ["a"], "sort": 1}) == [
        "unknown physical option cluster_by",
        "unknown physical option sort",
    ]


def test_render_default(d):
    assert d.render_default("current_timestamp") == "CURRENT_TIMESTAMP"
    assert d.render_default("false") == "FALSE"
    assert d.render_default("42") == "42"


def test_normalize_default(d):
    assert d.normalize_default("('x'::varchar)") == "'x'"
    assert d.normalize_default("(0)") == "0"
    assert d.normalize_default("CURRENT_DATE") == "current_date"
    assert d.normalize_default(None) is None


def test_mode_suffix(d):
    assert d.mode_suffix("unique", "native") == ""
    assert d.mode_suffix("unique", "informational") == " NOT ENFORCED"