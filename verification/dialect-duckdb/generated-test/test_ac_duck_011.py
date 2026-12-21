# hotdocs-criterion: sha256:79d154c4ee0e1bd2e6303c8fc36ab110446e21c6620ccc46dc802fc8430feec3
import re

import duckdb

import dialect_duckdb


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _run_queries(con, queries):
    rows = {}
    for name in queries:
        sql = queries[name]
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return rows


def _norm_expr(text):
    text = str(text).lower()
    text = text.replace('"', "")
    text = re.sub(r"[()\s]", "", text)
    return text


def _build():
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE p (id BIGINT PRIMARY KEY)")
    con.execute("CREATE TABLE q (id BIGINT PRIMARY KEY)")
    con.execute(
        "CREATE TABLE t ("
        "a_b INTEGER, c INTEGER, a INTEGER, b_c INTEGER, r BIGINT, "
        "UNIQUE (a_b, c), UNIQUE (a, b_c), "
        "FOREIGN KEY (r) REFERENCES p (id), "
        "FOREIGN KEY (r) REFERENCES q (id), "
        "CHECK (a > 0), CHECK (a < 9), CHECK (a < c), CHECK (a > 0 AND c > 0))"
    )
    d = dialect_duckdb.dialect()
    queries = d.introspection_queries(["main"])
    rows = _run_queries(con, queries)
    catalog = d.build_catalog(rows)
    con.close()
    return catalog


def _find_node(catalog, uid):
    nodes = field(catalog, "nodes")
    if uid in nodes:
        return nodes[uid]
    for k in nodes:
        if str(k).lower() == uid.lower():
            return nodes[k]
    raise AssertionError("node " + repr(uid) + " not in catalog: " + repr(list(nodes)))


def test_ac_duck_011_shared_constraint_names_kept_apart():
    catalog = _build()
    node = _find_node(catalog, "table.main.t")

    # unique keys
    uks = field(node, "unique_keys")
    assert len(uks) == 2, uks
    uk_cols = sorted(tuple(str(c).lower() for c in field(k, "columns")) for k in uks)
    assert uk_cols == sorted([("a_b", "c"), ("a", "b_c")])

    # foreign keys
    fks = field(node, "foreign_keys")
    assert len(fks) == 2, fks
    refs = sorted(str(field(fk, "ref_unique_id")).lower() for fk in fks)
    assert refs == ["table.main.p", "table.main.q"]
    for fk in fks:
        assert [str(c).lower() for c in field(fk, "columns")] == ["r"]
        assert [str(c).lower() for c in field(fk, "referenced_columns")] == ["id"]

    # checks
    checks = field(node, "checks")
    assert len(checks) == 4, checks
    exprs = sorted(_norm_expr(field(ck, "expression")) for ck in checks)
    expected = sorted(_norm_expr(e) for e in ["a > 0", "a < 9", "a < c", "a > 0 and c > 0"])
    assert exprs == expected