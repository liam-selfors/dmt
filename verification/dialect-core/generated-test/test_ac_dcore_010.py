# hotdocs-criterion: sha256:9904948ef16ddb389c1fcdacdb2c34015bf7fa33d03d6da04993b9a3150cb7c2
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_paths():
    roots = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                roots.append(p)
                break
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        roots.insert(0, cwd_gen)
    out = []
    for g in roots:
        base = g / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


def _manifest_types():
    for path in _candidate_paths():
        try:
            existing = sys.modules.get("manifest_types")
            if existing is not None:
                f = getattr(existing, "__file__", None)
                if f is not None and Path(f).resolve() == path.resolve():
                    return existing
            return load_module(path, "manifest_types")
        except Exception:
            continue
    return None


def _make_node(database=None):
    mt = _manifest_types()
    if mt is not None:
        try:
            return mt.Node(
                unique_id="entity.shop.orders",
                resource_type="entity",
                package="shop",
                name="orders",
                database=database,
                schema="core",
            )
        except Exception:
            pass
    return SimpleNamespace(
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


def _make_column(nullable, default):
    mt = _manifest_types()
    if mt is not None:
        try:
            return mt.Column(
                name="amount", type="decimal(10,2)", nullable=nullable, default=default
            )
        except Exception:
            pass
    return SimpleNamespace(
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
        default_sql=False,
        default_printed=None,
    )


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o():
    return _make_node()


@pytest.fixture
def od():
    return _make_node("wh")


@pytest.fixture
def amt():
    return _make_column(False, "0")


@pytest.fixture
def amt2():
    return _make_column(True, None)


PREFIX = "ALTER TABLE core.orders"


def test_create_schema(d):
    assert d.create_schema("core") == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert d.create_schema("core", "wh") == ["CREATE SCHEMA IF NOT EXISTS wh.core"]


def test_relation_and_drop_table(d, o, od):
    assert d.relation(od) == "wh.core.orders"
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
    assert d.drop_column(o, "amount") == [
        "ALTER TABLE core.orders DROP COLUMN amount"
    ]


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
        PREFIX + " ALTER COLUMN amount SET NOT NULL"
    ]
    assert d.alter_column_nullable(o, amt2) == [
        PREFIX + " ALTER COLUMN amount DROP NOT NULL"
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