# hotdocs-criterion: sha256:3e74ad894bed218484d93747990b36ab79cdd42424808c1c9e506e2fa8aa2fc7
import sys

import duckdb
import pytest

import dialect_duckdb


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types(d):
    catalog = d.build_catalog({})
    module = sys.modules.get(type(catalog).__module__)
    assert module is not None
    assert hasattr(module, "manifest_from_dict")
    return module


def _column(name, type_, nullable=True):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _fk(name, cols, ref_uid, ref_cols, enforcement="native"):
    return {
        "name": name, "columns": cols, "ref_unique_id": ref_uid,
        "referenced_columns": ref_cols, "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one",
        "optional": False, "enforcement": enforcement,
    }


def _node(name, columns, pk_name, fks=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "main",
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": {"name": pk_name, "columns": ["id"], "enforcement": "native"},
        "unique_keys": [], "foreign_keys": fks or [], "checks": [],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _stake_dict(sub_mode, own_mode, with_note=False):
    cols = [_column("id", "bigint", False), _column("sid", "bigint"), _column("oid", "bigint")]
    if with_note:
        cols.append(_column("note", "string"))
    return _node("stake", cols, "pk_stake", [
        _fk("fk_sub", ["sid"], "entity.shop.subject", ["id"], sub_mode),
        _fk("fk_own", ["oid"], "entity.shop.owner", ["id"], own_mode),
    ])


def _node_dict(up_mode):
    cols = [_column("id", "bigint", False), _column("up", "bigint")]
    return _node("node", cols, "pk_node", [
        _fk("fk_up", ["up"], "entity.shop.node", ["id"], up_mode),
    ])


def _manifest(mt, stake, extra=None):
    nodes = {
        "entity.shop.subject": _node("subject", [_column("id", "bigint", False)], "pk_subject"),
        "entity.shop.owner": _node("owner", [_column("id", "bigint", False)], "pk_owner"),
        "entity.shop.stake": stake,
    }
    if extra is not None:
        nodes[extra["unique_id"]] = extra
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


def _get(manifest, uid):
    return field(manifest, "nodes")[uid]


def _run(con, statements):
    for sql in statements:
        con.execute(sql)


def _setup():
    con = duckdb.connect(":memory:")
    d = dialect_duckdb.dialect()
    mt = _manifest_types(d)
    m = _manifest(mt, _stake_dict("native", "native"))
    d.bind(m)
    _run(con, d.create_table(_get(m, "entity.shop.subject"), {"pk_subject": "native"}))
    _run(con, d.create_table(_get(m, "entity.shop.owner"), {"pk_owner": "native"}))
    _run(con, d.create_table(
        _get(m, "entity.shop.stake"),
        {"pk_stake": "native", "fk_sub": "native", "fk_own": "native"},
    ))
    con.execute("INSERT INTO main.subject (id) VALUES (1), (2)")
    con.execute("INSERT INTO main.owner (id) VALUES (1), (2)")
    con.execute("INSERT INTO main.stake (id, sid, oid) VALUES (1, 1, 1), (2, 2, 2)")
    return con, d, mt


def _introspect(con, d, table_name):
    queries = d.introspection_queries(["main"])
    rows = {}
    for qname, sql in queries.items():
        cur = con.execute(sql)
        cols = [desc[0] for desc in cur.description]
        rows[qname] = [dict(zip(cols, r)) for r in cur.fetchall()]
    catalog = d.build_catalog(rows)
    for n in field(catalog, "nodes").values():
        if str(field(n, "name")).lower() == table_name:
            return n
    raise AssertionError("table " + table_name + " not introspected")


def _execute_rebuild(con, statements):
    con.execute("BEGIN")
    try:
        _run(con, statements)
    except Exception:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def _stake_fks(con):
    return con.execute(
        "SELECT constraint_column_names, constraint_text FROM duckdb_constraints() "
        "WHERE schema_name = 'main' AND table_name = 'stake' "
        "AND constraint_type = 'FOREIGN KEY'"
    ).fetchall()


def _assert_fk_violation(con, sql):
    with pytest.raises(duckdb.Error) as exc:
        con.execute(sql)
    assert "foreign key" in str(exc.value).lower()


def test_rebuild_keeps_only_native_foreign_key():
    con, d, mt = _setup()
    old = _introspect(con, d, "stake")
    m = _manifest(mt, _stake_dict("test", "native"))
    d.bind(m)
    new = _get(m, "entity.shop.stake")
    statements = d.rebuild_table(old, new, {"pk_stake": "native", "fk_sub": "test", "fk_own": "native"})
    _execute_rebuild(con, statements)

    assert con.execute("SELECT id, sid, oid FROM main.stake ORDER BY id").fetchall() == [(1, 1, 1), (2, 2, 2)]

    fks = _stake_fks(con)
    assert len(fks) == 1
    cols, text = fks[0]
    assert [c.lower() for c in cols] == ["oid"]
    assert "owner" in text.lower()
    assert "subject" not in text.lower()

    con.execute("INSERT INTO main.stake (id, sid, oid) VALUES (3, 99, 1)")
    _assert_fk_violation(con, "INSERT INTO main.stake (id, sid, oid) VALUES (4, 1, 99)")


def test_rebuild_with_new_column_keeps_both_native_keys():
    con, d, mt = _setup()
    old = _introspect(con, d, "stake")
    m = _manifest(mt, _stake_dict("native", "native", with_note=True))
    d.bind(m)
    new = _get(m, "entity.shop.stake")
    statements = d.rebuild_table(old, new, {"pk_stake": "native", "fk_sub": "native", "fk_own": "native"})
    _execute_rebuild(con, statements)

    assert con.execute("SELECT id, sid, oid FROM main.stake ORDER BY id").fetchall() == [(1, 1, 1), (2, 2, 2)]

    fks = _stake_fks(con)
    assert len(fks) == 2
    listed = sorted(tuple(c.lower() for c in cols) for cols, _ in fks)
    assert listed == [("oid",), ("sid",)]
    texts = {tuple(c.lower() for c in cols): text.lower() for cols, text in fks}
    assert "subject" in texts[("sid",)]
    assert "owner" in texts[("oid",)]

    _assert_fk_violation(con, "INSERT INTO main.stake (id, sid, oid, note) VALUES (5, 99, 1, NULL)")
    _assert_fk_violation(con, "INSERT INTO main.stake (id, sid, oid, note) VALUES (6, 1, 99, NULL)")


def test_rebuild_self_referencing_native_key_is_unsupported():
    con, d, mt = _setup()
    m_test = _manifest(mt, _stake_dict("native", "native"), _node_dict("test"))
    d.bind(m_test)
    _run(con, d.create_table(_get(m_test, "entity.shop.node"), {"pk_node": "native", "fk_up": "test"}))
    old = _introspect(con, d, "node")

    m_native = _manifest(mt, _stake_dict("native", "native"), _node_dict("native"))
    d.bind(m_native)
    with pytest.raises(ValueError) as exc:
        d.rebuild_table(old, _get(m_native, "entity.shop.node"), {"pk_node": "native", "fk_up": "native"})
    assert type(exc.value).__name__ == "UnsupportedOperation"
    assert str(exc.value) == (
        "the foreign key fk_up references its own table, and DuckDB can't keep "
        "such a key through a rebuild; set its enforcement to test"
    )

    d.bind(m_test)
    d.rebuild_table(old, _get(m_test, "entity.shop.node"), {"pk_node": "native", "fk_up": "test"})