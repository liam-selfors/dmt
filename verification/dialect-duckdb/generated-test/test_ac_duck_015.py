# hotdocs-criterion: sha256:52ae14c6b37b801a19cd0d1f077904a51f5cc3372a7e5f6c101cac954b794242
import duckdb

import dialect_duckdb


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def has_field(value, name):
    if isinstance(value, dict):
        return name in value
    return hasattr(value, name)


DDL = [
    "CREATE TYPE mood AS ENUM ('ok', 'it''s fine', 'Sad')",
    "CREATE SEQUENCE tick",
    "CREATE TABLE main.g ("
    "id INTEGER, "
    "twice INTEGER GENERATED ALWAYS AS (id * 2), "
    "seven INTEGER GENERATED ALWAYS AS (3 + 4))",
    "CREATE TABLE main.t ("
    "id INTEGER, "
    "state mood, "
    "\"date\" DATE, "
    "started DATE DEFAULT CAST('2020-01-01' AS DATE), "
    "note VARCHAR DEFAULT 'id', "
    "code VARCHAR DEFAULT nextval('tick'), "
    "CHECK (id > 0))",
    "CREATE INDEX ix_note ON main.t (note)",
    "CREATE INDEX ix_lower ON main.t (lower(note))",
    "CREATE VIEW main.v AS SELECT id FROM main.t",
]


def run_queries(con, queries):
    rows = {}
    for name, sql in queries.items():
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        rows[name] = [dict(zip(names, r)) for r in cur.fetchall()]
    return rows


def find_node(catalog, schema, name):
    for node in field(catalog, "nodes").values():
        if (field(node, "schema") or "").lower() == schema and field(node, "name").lower() == name:
            return node
    raise AssertionError("no node " + schema + "." + name)


def find_column(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("no column " + name)


def norm_entries(entries):
    return [
        {"kind": field(e, "kind"), "name": field(e, "name"), "reason": field(e, "reason")}
        for e in entries
    ]


def build():
    con = duckdb.connect(":memory:")
    for stmt in DDL:
        con.execute(stmt)
    d = dialect_duckdb.dialect()
    queries = d.introspection_queries(["main"])
    rows = run_queries(con, queries)
    return d.build_catalog(rows)


def test_ac_duck_015_catalog_tells_what_a_model_cant_hold():
    catalog = build()

    # main.g generated columns
    g = find_node(catalog, "main", "g")
    twice = find_column(g, "twice")
    seven = find_column(g, "seven")
    assert field(twice, "default") is None
    assert field(seven, "default") is None
    twice_meta = field(twice, "meta")
    seven_meta = field(seven, "meta")
    assert "id" in twice_meta["generated"]
    assert "3 + 4" in seven_meta["generated"]
    g_meta = field(g, "meta")
    assert norm_entries(g_meta["unmodelled"]) == [
        {"kind": "column", "name": "twice", "reason": "a generated column can't be modelled yet"},
        {"kind": "column", "name": "seven", "reason": "a generated column can't be modelled yet"},
    ]

    # main.t enum column
    t = find_node(catalog, "main", "t")
    state = find_column(t, "state")
    assert field(state, "type") == "string"
    assert list(field(state, "accepted_values")) == ["ok", "it's fine", "Sad"]

    # defaults that are not generated
    started = find_column(t, "started")
    note = find_column(t, "note")
    assert "generated" not in field(started, "meta")
    assert "generated" not in field(note, "meta")
    assert field(started, "default") == "'2020-01-01'"
    assert field(note, "default") == "'id'"

    # sequence default
    code = find_column(t, "code")
    assert field(code, "identity") is False
    printed = field(code, "default_printed")
    assert isinstance(printed, str)
    assert printed.startswith("nextval(")

    # unmodelled index, indexes, checks
    t_meta = field(t, "meta")
    assert norm_entries(t_meta["unmodelled"]) == [
        {
            "kind": "index",
            "name": "ix_lower",
            "reason": "an expression or partial index can't be modelled yet",
        }
    ]
    assert [field(i, "name") for i in field(t, "indexes")] == ["ix_note"]
    assert len(field(t, "checks")) == 1

    # views on the platform
    assert field(catalog, "platform") == {
        "views": [{"schema": "main", "name": "v", "kind": "view"}]
    }