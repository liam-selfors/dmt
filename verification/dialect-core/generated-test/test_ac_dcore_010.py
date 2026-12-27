# hotdocs-criterion: sha256:1e428cc32fc987738a3827cc0fc2ce3955c723c302959f8f58ca83f67563288f
"""AC-DCORE-010: BaseDialect renderers return exactly the documented ANSI SQL."""

import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    here = Path(dialect_core.__file__).resolve()
    gens = [p for p in here.parents if p.name == "gen"]
    candidates = []
    for gen in gens:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            candidates.append(flat)
        elif pkg.is_file():
            candidates.append(pkg)
    if not candidates:
        return None
    path = candidates[0].resolve()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f is not None and Path(f).resolve() == path:
            return existing
    return load_module(str(path), "manifest_types")


MT = _manifest_types()


def make_node(database):
    kwargs = dict(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=database,
        schema="core",
    )
    return MT.Node(**kwargs)


def make_column(nullable, default):
    return MT.Column(
        name="amount", type="decimal(10,2)", nullable=nullable, default=default
    )


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o():
    return make_node(None)


@pytest.fixture
def od():
    return make_node("wh")


@pytest.fixture
def amt():
    return make_column(False, "0")


@pytest.fixture
def amt2():
    return make_column(True, None)


def test_schema_and_relation(d, o, od):
    assert d.create_schema("core") == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert d.create_schema("core", "wh") == ["CREATE SCHEMA IF NOT EXISTS wh.core"]
    assert d.relation(od) == "wh.core.orders"
    assert d.drop_table(o) == ["DROP TABLE core.orders"]
    assert d.rename_table(o, "orders_v2") == [
        "ALTER TABLE core.orders RENAME TO orders_v2"
    ]


def test_column_renderers(d, o, amt, amt2):
    assert d.add_column(o, amt) == [
        "ALTER TABLE core.orders ADD COLUMN amount DECIMAL(10,2) DEFAULT 0 NOT NULL"
    ]
    assert d.drop_column(o, "amount") == ["ALTER TABLE core.orders DROP COLUMN amount"]
    assert d.rename_column(o, "amount", "total") == [
        "ALTER TABLE core.orders RENAME COLUMN amount TO total"
    ]
    assert d.alter_column_type(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DATA TYPE DECIMAL(10,2)"
    ]
    assert d.alter_column_nullable(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET NOT NULL"
    ]
    assert d.alter_column_nullable(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP NOT NULL"
    ]
    assert d.alter_column_default(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"
    ]
    assert d.alter_column_default(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"
    ]


def test_constraint_renderers(d, o):
    assert d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) == (
        "UNIQUE (a, b)"
    )
    assert d.drop_constraint(o, "unique", "uq") == [
        "ALTER TABLE core.orders DROP CONSTRAINT uq"
    ]


def test_query_wrappers(d):
    assert d.count_query("SELECT 1") == (
        "SELECT COUNT(*) AS dmt_count FROM (SELECT 1) dmt_c"
    )
    assert d.limit_query("SELECT 1", 5) == "SELECT * FROM (SELECT 1) dmt_s LIMIT 5"


def test_validate_physical(d):
    assert d.validate_physical({}) == []
    assert d.validate_physical({"cluster_by": ["a"], "sort": 1}) == [
        "unknown physical option cluster_by",
        "unknown physical option sort",
    ]


def test_defaults(d):
    assert d.render_default("current_timestamp") == "CURRENT_TIMESTAMP"
    assert d.render_default("false") == "FALSE"
    assert d.render_default("42") == "42"
    assert d.normalize_default("('x'::varchar)") == "'x'"
    assert d.normalize_default("(0)") == "0"
    assert d.normalize_default("CURRENT_DATE") == "current_date"
    assert d.normalize_default(None) is None


def test_mode_suffix(d):
    assert d.mode_suffix("unique", "native") == ""
    assert d.mode_suffix("unique", "informational") == " NOT ENFORCED"