# hotdocs-criterion: sha256:e1e9b3e682bc35055a13cfd2875c2405277762537fd1df409512fe5085efce15
"""AC-DUCK-012: add_column for an identity column on DuckDB (R-DUCK-011)."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_duckdb

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


@pytest.fixture
def dialect():
    return dialect_duckdb.dialect()


@pytest.fixture
def mt(dialect):
    # Create the dialect first so that any copy of manifest-types it loaded is reused.
    return _dependency("manifest-types")


def _node(mt):
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="main",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="name", type="string", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="native"),
    )


MODES = {"pk_t": "native"}


def _create(con, dialect, node):
    for stmt in dialect.create_table(node, MODES):
        con.execute(stmt)


def _seq_column(mt):
    return mt.Column(name="seq", type="bigint", nullable=False, identity=True)


def _catalog_rows(con, dialect):
    rows = {}
    for name, sql in dialect.introspection_queries(["main"]).items():
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return rows


def test_add_identity_column_with_rows(dialect, mt):
    node = _node(mt)
    con = duckdb.connect(":memory:")
    _create(con, dialect, node)
    con.execute("INSERT INTO main.t (id, name) VALUES (10, 'a'), (20, 'b')")

    stmts = dialect.add_column(node, _seq_column(mt))

    assert len(stmts) == 3, stmts
    assert stmts[0] == "CREATE SEQUENCE IF NOT EXISTS main.t_seq_seq"
    add = stmts[1]
    assert add.startswith("ALTER TABLE"), add
    assert "ADD COLUMN" in add, add
    assert "nextval('main.t_seq_seq')" in add, add
    assert "IDENTITY" not in add.upper(), add
    assert "NOT NULL" not in add.upper(), add
    assert stmts[2].startswith("ALTER TABLE"), stmts[2]
    assert stmts[2].endswith("ALTER COLUMN seq SET NOT NULL"), stmts[2]

    for stmt in stmts:
        con.execute(stmt)

    seqs = sorted(r[0] for r in con.execute("SELECT seq FROM main.t").fetchall())
    assert seqs == [1, 2]

    con.execute("INSERT INTO main.t (id, name) VALUES (30, 'c')")
    assert con.execute("SELECT seq FROM main.t WHERE id = 30").fetchall() == [(3,)]

    with pytest.raises(duckdb.Error):
        con.execute("INSERT INTO main.t (id, name, seq) VALUES (40, 'd', NULL)")

    catalog = dialect.build_catalog(_catalog_rows(con, dialect))
    nodes = field(catalog, "nodes")
    matches = [n for n in nodes.values() if str(field(n, "name")).lower() == "t"]
    assert len(matches) == 1, list(nodes)
    cols = [c for c in field(matches[0], "columns") if str(field(c, "name")).lower() == "seq"]
    assert len(cols) == 1
    seq = cols[0]
    assert field(seq, "identity") is True
    assert field(seq, "nullable") is False
    assert field(seq, "default") is None


def test_add_identity_column_on_empty_table(dialect, mt):
    node = _node(mt)
    con = duckdb.connect(":memory:")
    _create(con, dialect, node)

    stmts = dialect.add_column(node, _seq_column(mt))
    assert len(stmts) == 3, stmts
    for stmt in stmts:
        con.execute(stmt)

    con.execute("INSERT INTO main.t (id, name) VALUES (1, 'x')")
    assert con.execute("SELECT seq FROM main.t").fetchall() == [(1,)]


def test_add_non_identity_column_unchanged(dialect, mt):
    node = _node(mt)
    note = mt.Column(name="note", type="string", nullable=True)

    stmts = dialect.add_column(node, note)
    expected = "ALTER TABLE " + dialect.relation(node) + " ADD COLUMN " + dialect.column_definition(note)
    assert stmts == [expected]

    con = duckdb.connect(":memory:")
    _create(con, dialect, node)
    for stmt in stmts:
        con.execute(stmt)