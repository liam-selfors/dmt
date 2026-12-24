# hotdocs-criterion: sha256:d83d742fcac40480077d5a2689042114aa38407070325aee4395d83394147946
"""AC-DCORE-012 (covers R-DCORE-005): BaseDialect renderers return exactly
the statements the dialect protocol tables state."""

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
    except Exception:
        pass
    seen.append(Path.cwd() / "gen")
    for p in Path(__file__).resolve().parents:
        seen.append(p / "gen")
    return seen


def _find_manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        try:
            return load_module(str(path), "manifest_types")
        except Exception:
            continue
    return None


class _Builders:
    def __init__(self):
        self.mt = _find_manifest_types()

    def column(self, name, type_, nullable=True, default=None):
        if self.mt is not None:
            return self.mt.Column(name=name, type=type_, nullable=nullable, default=default)
        return SimpleNamespace(
            name=name, type=type_, nullable=nullable, default=default,
            identity=False, description="", classification=None, tags=[],
            accepted_values=None, meta={}, renamed_from=None,
            default_sql=False, default_printed=None,
        )

    def key(self, name, columns):
        if self.mt is not None:
            return self.mt.KeyConstraint(name=name, columns=list(columns))
        return SimpleNamespace(name=name, columns=list(columns), enforcement="auto")

    def index(self, name, columns, unique=False):
        if self.mt is not None:
            return self.mt.Index(name=name, columns=list(columns), unique=unique)
        return SimpleNamespace(name=name, columns=list(columns), unique=unique)

    def node(self, columns, primary_key=None, indexes=None):
        kwargs = dict(
            unique_id="entity.shop.orders",
            resource_type="entity",
            package="shop",
            name="orders",
            database=None,
            schema="core",
            columns=columns,
            primary_key=primary_key,
            indexes=list(indexes or []),
            original_file_path="models/orders.yml",
        )
        if self.mt is not None:
            return self.mt.Node(**kwargs)
        kwargs.update(
            source_name=None, description="", subject_area=None, tags=[],
            owner=None, meta={}, unique_keys=[], foreign_keys=[], checks=[],
            physical={}, grants=[], renamed_from=None,
        )
        return SimpleNamespace(**kwargs)


@pytest.fixture
def b():
    return _Builders()


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o(b):
    return b.node(
        [
            b.column("id", "integer", nullable=False),
            b.column("legacy", "string(10)"),
        ]
    )


def _nw_columns(b):
    return [
        b.column("id", "integer", nullable=False),
        b.column("amount", "decimal(10,2)", nullable=False, default="0"),
    ]


@pytest.fixture
def nw(b):
    return b.node(_nw_columns(b), primary_key=b.key("pk_orders", ["id"]))


@pytest.fixture
def nwi(b):
    return b.node(
        _nw_columns(b),
        primary_key=b.key("pk_orders", ["id"]),
        indexes=[b.index("ix_amount", ["amount"], unique=False)],
    )


CREATE_TMP = (
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)

REBUILD = [
    CREATE_TMP,
    "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
    "DROP TABLE core.orders",
    "ALTER TABLE core.orders__dmt_new RENAME TO orders",
]


def test_rebuild_table_without_indexes(d, o, nw):
    assert list(d.rebuild_table(o, nw, {"pk_orders": "native"})) == REBUILD


def test_rebuild_table_recreates_indexes_last(d, o, nwi):
    assert list(d.rebuild_table(o, nwi, {"pk_orders": "native"})) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(d, nwi):
    assert list(d.create_table(nwi, {"pk_orders": "native"}, indexes=False)) == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")"
    ]


def test_add_constraint_informational(d, o):
    assert list(
        d.add_constraint(o, "unique", {"name": "uq_o", "columns": ["id"]}, "informational")
    ) == ["ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"]


def test_create_index(d, o):
    assert list(
        d.create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False})
    ) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    assert list(
        d.create_index(o, {"name": "ix_o", "columns": ["id"], "unique": True})
    ) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index(d, o):
    assert list(d.drop_index(o, "ix_o")) == ["DROP INDEX core.ix_o"]


def test_grant_one_statement_per_role(d, o):
    assert list(d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]})) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all_privileges(d, o):
    assert list(d.grant(o, {"privilege": "all", "to": ["admin"]})) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]


def test_revoke(d, o):
    assert list(d.revoke(o, {"privilege": "select", "to": ["bi"]})) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]