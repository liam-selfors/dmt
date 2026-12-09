# hotdocs-criterion: sha256:8bb3b8e981ed10eb23f1a62bef465046318e3323d94e947e61b389004bce4a97
import importlib.util
import sys
from pathlib import Path

import duckdb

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


def _load_dependency(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _build_node(mt):
    id_col = mt.Column(name="id", type="bigint", nullable=False, identity=True)
    name_col = mt.Column(name="name", type="string")
    pk = mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="native")
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="main",
        columns=[id_col, name_col],
        primary_key=pk,
        original_file_path="models/t.yml",
    )


def _run_query(con, sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def test_ac_duck_004_identity_via_sequence():
    gen = _gen_dir()
    repo_root = str(gen.parent)
    mt = _load_dependency("manifest-types")
    d = dialect_duckdb.dialect(repo_root=repo_root)

    node = _build_node(mt)
    modes = {"pk_t": "native"}

    statements = d.create_table(node, modes)
    assert statements[0] == "CREATE SEQUENCE IF NOT EXISTS main.t_id_seq"

    con = duckdb.connect(":memory:")
    try:
        for stmt in statements:
            con.execute(stmt)
        con.execute("INSERT INTO main.t (name) VALUES ('a')")
        con.execute("INSERT INTO main.t (name) VALUES ('b')")
        ids = [r[0] for r in con.execute("SELECT id FROM main.t ORDER BY id").fetchall()]
        assert ids == [1, 2]

        queries = d.introspection_queries(["main"])
        rows = {qname: _run_query(con, sql) for qname, sql in queries.items()}
    finally:
        con.close()

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    matches = [
        n for n in nodes.values()
        if str(field(n, "name")).lower() == "t" and str(field(n, "schema")).lower() == "main"
    ]
    assert len(matches) == 1
    cat_node = matches[0]
    id_cols = [c for c in field(cat_node, "columns") if str(field(c, "name")).lower() == "id"]
    assert len(id_cols) == 1
    id_col = id_cols[0]
    assert field(id_col, "identity") is True
    assert field(id_col, "default") is None

    drops = d.drop_table(node)
    assert drops[-1] == "DROP SEQUENCE IF EXISTS main.t_id_seq"