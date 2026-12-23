# hotdocs-criterion: sha256:f6982bb1563f573c3a2fb960f5554d0123ee5eee45f2e70616f69808236776e6
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_duckdb


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen")


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _mro_names(exc):
    return [cls.__name__ for cls in type(exc).__mro__]


def _make_node(mt):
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
        original_file_path="models/t.yml",
    )


def _run_rows(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def test_ac_duck_012_add_identity_column():
    duckdb = pytest.importorskip("duckdb")

    d = dialect_duckdb.dialect()
    mt = load_dep("manifest-types")

    node = _make_node(mt)
    con = duckdb.connect(":memory:")

    for stmt in d.create_table(node, {"pk_t": "native"}):
        con.execute(stmt)
    con.execute("INSERT INTO main.t (id, name) VALUES (10, 'a'), (20, 'b')")

    seq_col = mt.Column(name="seq", type="bigint", nullable=True, identity=True)
    stmts = d.add_column(node, seq_col)

    assert len(stmts) == 2, stmts
    assert stmts[0] == "CREATE SEQUENCE IF NOT EXISTS main.t_seq_seq"
    alter = stmts[1]
    assert alter.startswith("ALTER TABLE")
    assert "ADD COLUMN" in alter
    assert "nextval('main.t_seq_seq')" in alter
    assert "IDENTITY" not in alter.upper()

    con.execute("BEGIN")
    for stmt in stmts:
        con.execute(stmt)
    con.execute("COMMIT")

    seqs = sorted(r[0] for r in con.execute("SELECT seq FROM main.t").fetchall())
    assert seqs == [1, 2]

    con.execute("INSERT INTO main.t (id, name) VALUES (30, 'c')")
    row = con.execute("SELECT seq FROM main.t WHERE id = 30").fetchone()
    assert row[0] == 3

    # build_catalog reports seq with identity True and default None
    queries = d.introspection_queries(["main"])
    rows = {qname: _run_rows(con, sql) for qname, sql in queries.items()}
    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    matches = [n for n in nodes.values() if str(field(n, "name")).lower() == "t"]
    assert len(matches) == 1, list(nodes.keys())
    cols = [c for c in field(matches[0], "columns") if str(field(c, "name")).lower() == "seq"]
    assert len(cols) == 1
    assert field(cols[0], "identity") is True
    assert field(cols[0], "default") is None

    # required identity column is refused
    seq2 = mt.Column(name="seq2", type="bigint", nullable=False, identity=True)
    with pytest.raises(Exception) as ei:
        d.add_column(node, seq2)
    assert "UnsupportedOperation" in _mro_names(ei.value)
    assert isinstance(ei.value, ValueError)
    assert str(ei.value) == "add_column of a required identity column is not supported on duckdb"

    # any other column is unchanged
    note = mt.Column(name="note", type="string", nullable=True)
    assert list(d.add_column(node, note)) == ["ALTER TABLE main.t ADD COLUMN note VARCHAR"]

    con.close()