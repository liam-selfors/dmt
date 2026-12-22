# hotdocs-criterion: sha256:d7b57126825acb0c84152648e0e0cdd7bed6d1072000c85d2644df2b70240b4b
"""AC-DCORE-012: BaseDialect renderers (rebuild_table, create_table without
indexes, add_constraint informational, create_index, drop_index, grant,
revoke) return exactly the documented statements."""

import importlib.util
import os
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


def _gen_dir():
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _load_manifest_types():
    gen = _gen_dir()
    if gen is None:
        pytest.skip("cannot locate gen directory for manifest-types")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    if not path.is_file():
        pytest.skip("manifest-types not found")
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


@pytest.fixture(scope="module")
def mt():
    return _load_manifest_types()


def _column(mt, name, type_, nullable=True, default=None):
    return mt.Column(
        name=name,
        type=type_,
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


def _node(mt, columns, primary_key=None, indexes=None):
    return mt.Node(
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
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=list(indexes or []),
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o(mt):
    return _node(
        mt,
        [
            _column(mt, "id", "integer", nullable=False),
            _column(mt, "legacy", "string(10)"),
        ],
    )


def _nw_columns(mt):
    return [
        _column(mt, "id", "integer", nullable=False),
        _column(mt, "amount", "decimal(10,2)", nullable=False, default="0"),
    ]


def _pk(mt):
    return mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="auto")


@pytest.fixture
def nw(mt):
    return _node(mt, _nw_columns(mt), primary_key=_pk(mt))


@pytest.fixture
def nwi(mt):
    return _node(
        mt,
        _nw_columns(mt),
        primary_key=_pk(mt),
        indexes=[mt.Index(name="ix_amount", columns=["amount"], unique=False)],
    )


CREATE_NEW = (
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)

REBUILD = [
    CREATE_NEW,
    "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
    "DROP TABLE core.orders",
    "ALTER TABLE core.orders__dmt_new RENAME TO orders",
]


def test_rebuild_table(d, o, nw):
    assert d.rebuild_table(o, nw, {"pk_orders": "native"}) == REBUILD


def test_rebuild_table_with_index(d, o, nwi):
    assert d.rebuild_table(o, nwi, {"pk_orders": "native"}) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(d, nwi):
    assert d.create_table(nwi, {"pk_orders": "native"}, indexes=False) == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")"
    ]


def test_add_constraint_informational(d, o):
    assert d.add_constraint(
        o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational"
    ) == ["ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"]


def test_create_index(d, o):
    assert d.create_index(
        o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False}
    ) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    assert d.create_index(
        o, {"name": "ix_o", "columns": ["id"], "unique": True}
    ) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index(d, o):
    assert d.drop_index(o, "ix_o") == ["DROP INDEX core.ix_o"]


def test_grant_select(d, o):
    assert d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]}) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all(d, o):
    assert d.grant(o, {"privilege": "all", "to": ["admin"]}) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]


def test_revoke(d, o):
    assert d.revoke(o, {"privilege": "select", "to": ["bi"]}) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]