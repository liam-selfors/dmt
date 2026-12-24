# hotdocs-criterion: sha256:73e886ff5ce46b05642770abe0d585bf6cc06e74a2714c65abbc1cbf24eeff18
"""AC-DCORE-010: BaseDialect renderers return exactly the documented ANSI SQL."""

import dataclasses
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


def _candidate_manifest_types_paths():
    paths = []
    here = Path(dialect_core.__file__).resolve()
    for parent in here.parents:
        gens = []
        if parent.name == "gen":
            gens.append(parent)
        if (parent / "gen").is_dir():
            gens.append(parent / "gen")
        for gen in gens:
            base = gen / "manifest-types"
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            if flat.is_file():
                paths.append(flat)
            elif pkg.is_file():
                paths.append(pkg)
    return paths


@dataclasses.dataclass
class _Column:
    name: str = None
    type: str = None
    nullable: bool = True
    default: object = None
    identity: bool = False
    description: str = ""
    classification: object = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: object = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: object = None
    default_sql: bool = False
    default_printed: object = None


@dataclasses.dataclass
class _Node:
    unique_id: str = None
    resource_type: str = None
    package: str = None
    name: str = None
    database: object = None
    schema: str = None
    source_name: object = None
    description: str = ""
    subject_area: object = None
    tags: list = dataclasses.field(default_factory=list)
    owner: object = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: object = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: object = None
    original_file_path: object = None


_MT_CACHE = {}


def _types():
    if "types" in _MT_CACHE:
        return _MT_CACHE["types"]
    node_cls, col_cls = _Node, _Column
    try:
        for path in _candidate_manifest_types_paths():
            existing = sys.modules.get("manifest_types")
            mod = None
            if existing is not None:
                ef = getattr(existing, "__file__", None)
                if ef and Path(ef).resolve() == path.resolve():
                    mod = existing
            if mod is None:
                mod = load_module(str(path), "manifest_types")
            if hasattr(mod, "Node") and hasattr(mod, "Column"):
                node_cls, col_cls = mod.Node, mod.Column
                break
    except Exception:
        node_cls, col_cls = _Node, _Column
    _MT_CACHE["types"] = (node_cls, col_cls)
    return node_cls, col_cls


def make_node(database):
    node_cls, _ = _types()
    return node_cls(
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


def make_column(nullable, default):
    _, col_cls = _types()
    return col_cls(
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


def test_schema_and_relation(d, od):
    assert d.create_schema("core") == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert d.create_schema("core", "wh") == ["CREATE SCHEMA IF NOT EXISTS wh.core"]
    assert d.relation(od) == "wh.core.orders"


def test_table_renderers(d, o):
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
    prefix = "ALTER TABLE core.orders"
    assert d.alter_column_nullable(o, amt) == [prefix + " ALTER COLUMN amount SET NOT NULL"]
    assert d.alter_column_nullable(o, amt2) == [prefix + " ALTER COLUMN amount DROP NOT NULL"]
    assert d.alter_column_default(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"
    ]
    assert d.alter_column_default(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"
    ]


def test_constraint_renderers(d, o):
    assert d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) == "UNIQUE (a, b)"
    assert d.drop_constraint(o, "unique", "uq") == [
        "ALTER TABLE core.orders DROP CONSTRAINT uq"
    ]


def test_query_wrappers(d):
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