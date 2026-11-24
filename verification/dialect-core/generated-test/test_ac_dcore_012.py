# hotdocs-criterion: sha256:aacf461ad60f6b06efa2410abcd626d2d2db18f5da4ab6de1e7b18cc038300e6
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
    starts = [Path(dialect_core.__file__).resolve(), Path.cwd().resolve(), Path(__file__).resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        if (base / "manifest_types.py").is_file():
            path = base / "manifest_types.py"
        elif (base / "manifest_types" / "__init__.py").is_file():
            path = base / "manifest_types" / "__init__.py"
        else:
            continue
        existing = sys.modules.get("manifest_types")
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and os.path.realpath(f) == os.path.realpath(str(path)):
                return existing
        try:
            return load_module(str(path), "manifest_types")
        except Exception:
            continue
    return None


_MT = []


def mt():
    if not _MT:
        _MT.append(_manifest_types())
    return _MT[0]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_, nullable=True, default=None):
    m = mt()
    if m is not None:
        return m.Column(name=name, type=type_, nullable=nullable, default=default)
    return SimpleNamespace(
        name=name, type=type_, nullable=nullable, default=default, identity=False,
        description="", classification=None, tags=[], accepted_values=None,
        meta={}, renamed_from=None,
    )


def _key(name, columns):
    m = mt()
    if m is not None:
        return m.KeyConstraint(name=name, columns=columns, enforcement="auto")
    return SimpleNamespace(name=name, columns=columns, enforcement="auto")


def _index(name, columns, unique=False):
    m = mt()
    if m is not None:
        return m.Index(name=name, columns=columns, unique=unique)
    return SimpleNamespace(name=name, columns=columns, unique=unique)


def _node(columns, primary_key=None, indexes=None):
    m = mt()
    kwargs = dict(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=columns,
        primary_key=primary_key,
        indexes=list(indexes or []),
        original_file_path="models/orders.yml",
    )
    if m is not None:
        return m.Node(**kwargs)
    full = dict(
        database=None, source_name=None, description="", subject_area=None,
        tags=[], owner=None, meta={}, unique_keys=[], foreign_keys=[],
        checks=[], physical={}, grants=[], renamed_from=None,
    )
    full.update(kwargs)
    return SimpleNamespace(**full)


def make_o():
    return _node([
        _column("id", "integer", nullable=False),
        _column("legacy", "string(10)"),
    ])


def make_nw(with_index=False):
    indexes = [_index("ix_amount", ["amount"], False)] if with_index else []
    return _node(
        [
            _column("id", "integer", nullable=False),
            _column("amount", "decimal(10,2)", nullable=False, default="0"),
        ],
        primary_key=_key("pk_orders", ["id"]),
        indexes=indexes,
    )


MODES = {"pk_orders": "native"}

REBUILD = [
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")",
    "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
    "DROP TABLE core.orders",
    "ALTER TABLE core.orders__dmt_new RENAME TO orders",
]

CREATE_NWI = (
    "CREATE TABLE core.orders (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


def test_rebuild_table_without_indexes(d):
    result = d.rebuild_table(make_o(), make_nw(), dict(MODES))
    assert isinstance(result, list)
    assert result == REBUILD


def test_rebuild_table_with_index(d):
    result = d.rebuild_table(make_o(), make_nw(with_index=True), dict(MODES))
    assert isinstance(result, list)
    assert result == REBUILD + ["CREATE INDEX ix_amount ON core.orders (amount)"]


def test_create_table_without_indexes(d):
    result = d.create_table(make_nw(with_index=True), dict(MODES), indexes=False)
    assert isinstance(result, list)
    assert result == [CREATE_NWI]


def test_add_constraint_informational(d):
    result = d.add_constraint(make_o(), "unique", {"name": "uq_o", "columns": ["id"]}, "informational")
    assert isinstance(result, list)
    assert result == ["ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"]


def test_create_index(d):
    o = make_o()
    r1 = d.create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False})
    assert isinstance(r1, list)
    assert r1 == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    r2 = d.create_index(o, {"name": "ix_o", "columns": ["id"], "unique": True})
    assert isinstance(r2, list)
    assert r2 == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index(d):
    result = d.drop_index(make_o(), "ix_o")
    assert isinstance(result, list)
    assert result == ["DROP INDEX core.ix_o"]


def test_grant_select(d):
    result = d.grant(make_o(), {"privilege": "select", "to": ["analyst", "bi"]})
    assert isinstance(result, list)
    assert result == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all(d):
    result = d.grant(make_o(), {"privilege": "all", "to": ["admin"]})
    assert isinstance(result, list)
    assert result == ["GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"]


def test_revoke(d):
    result = d.revoke(make_o(), {"privilege": "select", "to": ["bi"]})
    assert isinstance(result, list)
    assert result == ["REVOKE SELECT ON TABLE core.orders FROM bi"]