# hotdocs-criterion: sha256:a5a9e291aee33a85dcf99b0c764138f7af3f46b5e20f0c08e6cec20513ed6319
"""AC-DUCK-013: identity sequences survive a rebuild and go with their column (R-DUCK-012)."""

import copy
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


def _looks_like_manifest_types(module):
    return all(
        hasattr(module, attr)
        for attr in ("Node", "Column", "KeyConstraint", "manifest_from_dict", "manifest_to_dict")
    )


def _candidate_gen_dirs():
    seen = []
    here = Path(dialect_duckdb.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            seen.append(p)
        seen.append(p / "gen")
    seen.append(Path(os.getcwd()).resolve() / "gen")
    seen.append(Path(__file__).resolve().parent / "gen")
    for p in Path(__file__).resolve().parents:
        seen.append(p / "gen")
    out = []
    for g in seen:
        if g not in out and g.is_dir():
            out.append(g)
    return out


def get_manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and _looks_like_manifest_types(existing):
        return existing
    for module in list(sys.modules.values()):
        try:
            if module is not None and _looks_like_manifest_types(module):
                return module
        except Exception:
            continue
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            return load_module(str(path), "manifest_types")
    raise AssertionError("manifest-types could not be located")


def run_all(conn, statements):
    for s in statements:
        conn.execute(s)


def run_tx(conn, statements):
    conn.execute("BEGIN")
    run_all(conn, statements)
    conn.execute("COMMIT")


def catalog(d, conn):
    queries = d.introspection_queries(["main"])
    rows = {}
    for key, sql in queries.items():
        cur = conn.execute(sql)
        names = [c[0] for c in cur.description]
        rows[key] = [dict(zip(names, r)) for r in cur.fetchall()]
    return d.build_catalog(rows)


def find_table(cat, name):
    nodes = field(cat, "nodes")
    for n in nodes.values():
        if str(field(n, "name")).lower() == name and str(field(n, "schema")).lower() == "main":
            return n
    raise AssertionError("table main." + name + " not in catalog")


def sequences(conn):
    return set(
        conn.execute("SELECT schema_name, sequence_name FROM duckdb_sequences()").fetchall()
    )


def test_ac_duck_013_identity_sequences_survive_rebuild_and_go_with_column():
    d = dialect_duckdb.dialect()
    mt = get_manifest_types()
    conn = duckdb.connect(":memory:")

    def col(name, type_, nullable=True, identity=False):
        return mt.Column(name=name, type=type_, nullable=nullable, identity=identity)

    def make_node(name, columns, pk_name, uniques=()):
        return mt.Node(
            unique_id="entity.p." + name,
            resource_type="entity",
            package="p",
            name=name,
            database=None,
            schema="main",
            columns=columns,
            primary_key=mt.KeyConstraint(name=pk_name, columns=["id"], enforcement="native"),
            unique_keys=[
                mt.KeyConstraint(name=u, columns=[c], enforcement="native") for (u, c) in uniques
            ],
            original_file_path="models/" + name + ".yml",
        )

    t = make_node(
        "t",
        [
            col("id", "bigint", nullable=False, identity=True),
            col("name", "string"),
            col("code", "bigint", nullable=True, identity=True),
        ],
        "pk_t",
        uniques=[("uq_t_name", "name")],
    )
    modes = {"pk_t": "native", "uq_t_name": "native"}
    run_all(conn, d.create_table(t, modes))
    for v in ("a", "b", "c"):
        conn.execute("INSERT INTO main.t (name) VALUES (" + repr(v) + ")")

    # First rebuild: drop uq_t_name.
    new = copy.deepcopy(t)
    new.unique_keys = []
    new_modes = {"pk_t": "native"}
    old = find_table(catalog(d, conn), "t")
    run_tx(conn, d.rebuild_table(old, new, new_modes))

    assert conn.execute("SELECT id, name FROM main.t ORDER BY id").fetchall() == [
        (1, "a"),
        (2, "b"),
        (3, "c"),
    ]
    conn.execute("INSERT INTO main.t (name) VALUES ('d')")
    assert conn.execute("SELECT id FROM main.t WHERE name = 'd'").fetchall() == [(4,)]
    assert sequences(conn) == {("main", "t_id_seq"), ("main", "t_code_seq")}

    after = find_table(catalog(d, conn), "t")
    cols = {str(field(c, "name")).lower(): c for c in field(after, "columns")}
    for cname in ("id", "code"):
        assert field(cols[cname], "identity") is True
        assert field(cols[cname], "default") is None

    # Leftover from earlier releases: t__dmt_new_id_seq in use by id's default.
    conn.execute("CREATE SEQUENCE main.t__dmt_new_id_seq")
    conn.execute(
        "ALTER TABLE main.t ALTER COLUMN id SET DEFAULT nextval('main.t__dmt_new_id_seq')"
    )
    old2 = find_table(catalog(d, conn), "t")
    run_tx(conn, d.rebuild_table(old2, new, new_modes))
    conn.execute("INSERT INTO main.t (name) VALUES ('e')")
    assert conn.execute("SELECT id FROM main.t WHERE name = 'e'").fetchall() == [(5,)]
    assert sequences(conn) == {("main", "t_id_seq"), ("main", "t_code_seq")}

    # Fresh table t2: old built without identity, new with id identity.
    t2_old = make_node(
        "t2",
        [col("id", "bigint", nullable=False, identity=False), col("name", "string")],
        "pk_t2",
    )
    t2_modes = {"pk_t2": "native"}
    run_all(conn, d.create_table(t2_old, t2_modes))
    conn.execute("INSERT INTO main.t2 (id, name) SELECT id, name FROM main.t")
    assert ("main", "t2_id_seq") not in sequences(conn)
    max_id = conn.execute("SELECT max(id) FROM main.t2").fetchone()[0]
    t2_new = copy.deepcopy(t2_old)
    t2_new.columns[0].identity = True
    t2_old_cat = find_table(catalog(d, conn), "t2")
    run_tx(conn, d.rebuild_table(t2_old_cat, t2_new, t2_modes))
    conn.execute("INSERT INTO main.t2 (name) VALUES ('z')")
    assert conn.execute("SELECT id FROM main.t2 WHERE name = 'z'").fetchall() == [(max_id + 1,)]

    def t_sequences():
        return {s for s in sequences(conn) if not s[1].startswith("t2_")}

    # drop_column with the desired node, which no longer has the column.
    desired_no_code = copy.deepcopy(new)
    desired_no_code.columns = [c for c in desired_no_code.columns if c.name != "code"]
    run_all(conn, d.drop_column(desired_no_code, "code"))
    assert t_sequences() == {("main", "t_id_seq")}

    desired_no_name = copy.deepcopy(desired_no_code)
    desired_no_name.columns = [c for c in desired_no_name.columns if c.name != "name"]
    stmts = d.drop_column(desired_no_name, "name")
    assert len(stmts) >= 2
    assert stmts[-1] == "DROP SEQUENCE IF EXISTS main.t_name_seq"
    run_all(conn, stmts)
    assert t_sequences() == {("main", "t_id_seq")}