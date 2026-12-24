# hotdocs-criterion: sha256:263e4f7c6031de9ce35aa7e56f4ea48d6d3bb2d7a83621bdd7ee9df59307f93f
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tables():
    return [
        {"table_schema": "main", "table_name": "t", "comment": None},
        {"table_schema": "main", "table_name": "p", "comment": None},
        {"table_schema": "main", "table_name": "q", "comment": None},
    ]


def _columns():
    rows = []
    for i, name in enumerate(["a_b", "c", "a", "b_c", "r"], start=1):
        rows.append({
            "table_schema": "main", "table_name": "t", "column_name": name,
            "ordinal_position": i, "data_type": "INTEGER", "is_nullable": "YES",
            "column_default": None, "comment": None, "is_identity": "NO",
        })
    for table in ["p", "q"]:
        rows.append({
            "table_schema": "main", "table_name": table, "column_name": "id",
            "ordinal_position": 1, "data_type": "INTEGER", "is_nullable": "NO",
            "column_default": None, "comment": None, "is_identity": "NO",
        })
    return rows


def _checks():
    return [
        {"table_schema": "main", "table_name": "t", "constraint_name": "t_a_check",
         "check_clause": expr}
        for expr in ["a > 0", "a < 9", "a <> 5"]
    ]


def _key(column, ordinal, constraint_id=None, with_id=True):
    row = {
        "table_schema": "main", "table_name": "t", "constraint_name": "t_a_b_c_key",
        "constraint_type": "UNIQUE", "column_name": column, "ordinal_position": ordinal,
    }
    if with_id:
        row["constraint_id"] = constraint_id
    return row


def _key_rows():
    # order a_b, a, c, b_c
    return [
        _key("a_b", 1, 6),
        _key("a", 1, 7),
        _key("c", 2, 6),
        _key("b_c", 2, 7),
    ]


def _fk_rows():
    rows = []
    for cid, ref in [(10, "p"), (11, "q")]:
        rows.append({
            "table_schema": "main", "table_name": "t", "constraint_name": "t_r_id_fkey",
            "column_name": "r", "ordinal_position": 1, "ref_schema": "main",
            "ref_table": ref, "ref_column": "id", "on_delete": None, "on_update": None,
            "constraint_id": cid,
        })
    return rows


def _node(manifest, uid):
    nodes = field(manifest, "nodes")
    assert uid in nodes
    return nodes[uid]


def test_ac_dcore_018_same_named_constraints_kept():
    rows = {
        "tables": _tables(),
        "columns": _columns(),
        "checks": _checks(),
        "key_constraints": _key_rows(),
        "foreign_keys": _fk_rows(),
    }
    manifest = dialect_core.BaseDialect().build_catalog(rows)
    node = _node(manifest, "table.main.t")

    checks = field(node, "checks")
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    uks = field(node, "unique_keys")
    assert len(uks) == 2
    assert all(field(k, "name") == "t_a_b_c_key" for k in uks)
    cols = sorted(list(field(k, "columns")) for k in uks)
    assert cols == sorted([["a_b", "c"], ["a", "b_c"]])

    fks = field(node, "foreign_keys")
    assert len(fks) == 2
    assert all(field(f, "name") == "t_r_id_fkey" for f in fks)
    assert sorted(field(f, "ref_unique_id") for f in fks) == ["table.main.p", "table.main.q"]
    for f in fks:
        assert list(field(f, "columns")) == ["r"]


def test_ac_dcore_018_absent_constraint_id_is_one_value():
    rows = {
        "tables": _tables(),
        "columns": _columns(),
        "key_constraints": [
            _key("a_b", 1, with_id=False),
            _key("c", 2, with_id=False),
        ],
    }
    manifest = dialect_core.BaseDialect().build_catalog(rows)
    node = _node(manifest, "table.main.t")
    uks = field(node, "unique_keys")
    assert len(uks) == 1
    assert field(uks[0], "name") == "t_a_b_c_key"
    assert list(field(uks[0], "columns")) == ["a_b", "c"]