# hotdocs-criterion: sha256:b2655f0f1139901645fdae82572bf5118d455df978e255592cd6cef54da63195
import pytest

import dialect_core


class _Obj(dict):
    """A value readable both as a dict and by attribute."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)

    def __setattr__(self, name, value):
        self[name] = value


def _node(database=None):
    return _Obj(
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


def _column(nullable, default):
    return _Obj(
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


def test_drop_and_rename_column(d, o):
    assert d.drop_column(o, "amount") == ["ALTER TABLE core.orders DROP COLUMN amount"]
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


def test_constraint_body_and_drop_constraint(d, o):
    assert d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) == "UNIQUE (a, b)"
    assert d.drop_constraint(o, "unique", "uq") == [
        "ALTER TABLE core.orders DROP CONSTRAINT uq"
    ]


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