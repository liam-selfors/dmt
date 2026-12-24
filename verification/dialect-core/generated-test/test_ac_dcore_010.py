# hotdocs-criterion: sha256:68cb153f646bfde8dcb7bb9c1663ae315bf49f8eb730f55a20cbe1e643a73686
"""AC-DCORE-010: BaseDialect renderers and hooks return exactly the base SQL (R-DCORE-005)."""

import importlib.util
import os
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


def _candidate_gen_dirs():
    seen = []
    try:
        for p in Path(dialect_core.__file__).resolve().parents:
            if p.name == "gen":
                seen.append(p)
            if (p / "gen").is_dir():
                seen.append(p / "gen")
    except Exception:
        pass
    try:
        cwd = Path.cwd().resolve()
        for p in [cwd] + list(cwd.parents):
            if (p / "gen").is_dir():
                seen.append(p / "gen")
    except Exception:
        pass
    return seen


def _manifest_path():
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        if flat.is_file():
            return flat
        pkg = base / "manifest_types" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_MT_CACHE = {}


def _manifest_types():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    mt = None
    try:
        path = _manifest_path()
        if path is not None:
            existing = sys.modules.get("manifest_types")
            existing_file = getattr(existing, "__file__", None) if existing is not None else None
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                mt = existing
            else:
                mt = load_module(str(path), "manifest_types")
    except Exception:
        mt = None
    _MT_CACHE["mt"] = mt
    return mt


NODE_FIELDS = dict(
    unique_id="entity.shop.orders",
    resource_type="entity",
    package="shop",
    name="orders",
    database=None,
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


def _node(database=None):
    mt = _manifest_types()
    if mt is not None and hasattr(mt, "Node"):
        try:
            return mt.Node(
                unique_id="entity.shop.orders",
                resource_type="entity",
                package="shop",
                name="orders",
                database=database,
                schema="core",
                original_file_path="models/orders.yml",
            )
        except Exception:
            pass
    fields = dict(NODE_FIELDS)
    fields["tags"] = []
    fields["meta"] = {}
    fields["columns"] = []
    fields["unique_keys"] = []
    fields["foreign_keys"] = []
    fields["checks"] = []
    fields["indexes"] = []
    fields["physical"] = {}
    fields["grants"] = []
    fields["database"] = database
    return SimpleNamespace(**fields)


def _column(nullable, default):
    mt = _manifest_types()
    if mt is not None and hasattr(mt, "Column"):
        try:
            return mt.Column(name="amount", type="decimal(10,2)", nullable=nullable, default=default)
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
    return _node()


@pytest.fixture
def od():
    return _node("wh")


@pytest.fixture
def amt():
    return _column(False, "0")


@pytest.fixture
def amt2():
    return _column(True, None)


def test_create_schema(d):
    assert d.create_schema("core") == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert d.create_schema("core", "wh") == ["CREATE SCHEMA IF NOT EXISTS wh.core"]


def test_relation_and_drop_table(d, o, od):
    assert d.relation(od) == "wh.core.orders"
    assert d.drop_table(o) == ["DROP TABLE core.orders"]


def test_rename_table(d, o):
    assert d.rename_table(o, "orders_v2") == ["ALTER TABLE core.orders RENAME TO orders_v2"]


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
    prefix = "ALTER TABLE core.orders"
    assert d.alter_column_nullable(o, amt) == [prefix + " ALTER COLUMN amount SET NOT NULL"]
    assert d.alter_column_nullable(o, amt2) == [prefix + " ALTER COLUMN amount DROP NOT NULL"]


def test_alter_column_default(d, o, amt, amt2):
    assert d.alter_column_default(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"
    ]
    assert d.alter_column_default(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"
    ]


def test_constraint_body_unique(d):
    assert d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) == "UNIQUE (a, b)"


def test_drop_constraint(d, o):
    assert d.drop_constraint(o, "unique", "uq") == ["ALTER TABLE core.orders DROP CONSTRAINT uq"]


def test_count_and_limit_query(d):
    assert d.count_query("SELECT 1") == "SELECT COUNT(*) AS dmt_count FROM (SELECT 1) dmt_c"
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