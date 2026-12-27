# hotdocs-criterion: sha256:a529a3ce0b98feb79d42728045360f775b2ee72b9cc17f9959ca866b1e001f6d
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _table_row(name):
    return {"table_schema": "main", "table_name": name, "comment": None}


def _column_row(table, name, pos):
    return {
        "table_schema": "main",
        "table_name": table,
        "column_name": name,
        "ordinal_position": pos,
        "data_type": "INTEGER",
        "is_nullable": "YES",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def _key_row(column, pos, constraint_id=None, with_id=True):
    row = {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_b_c_key",
        "constraint_type": "UNIQUE",
        "column_name": column,
        "ordinal_position": pos,
    }
    if with_id:
        row["constraint_id"] = constraint_id
    return row


def _base_rows():
    columns = []
    for i, c in enumerate(["a_b", "c", "a", "b_c", "r"], start=1):
        columns.append(_column_row("t", c, i))
    columns.append(_column_row("p", "id", 1))
    columns.append(_column_row("q", "id", 1))
    return {
        "tables": [_table_row("t"), _table_row("p"), _table_row("q")],
        "columns": columns,
    }


def _node(manifest, uid):
    nodes = field(manifest, "nodes")
    return nodes[uid]


def test_ac_dcore_018_same_named_constraints_are_kept():
    rows = _base_rows()
    rows["checks"] = [
        {"table_schema": "main", "table_name": "t",
         "constraint_name": "t_a_check", "check_clause": "a > 0"},
        {"table_schema": "main", "table_name": "t",
         "constraint_name": "t_a_check", "check_clause": "a < 9"},
        {"table_schema": "main", "table_name": "t",
         "constraint_name": "t_a_check", "check_clause": "a <> 5"},
    ]
    rows["key_constraints"] = [
        _key_row("a_b", 1, 6),
        _key_row("a", 1, 7),
        _key_row("c", 2, 6),
        _key_row("b_c", 2, 7),
    ]
    rows["foreign_keys"] = [
        {"table_schema": "main", "table_name": "t",
         "constraint_name": "t_r_id_fkey", "column_name": "r",
         "ordinal_position": 1, "ref_schema": "main", "ref_table": "p",
         "ref_column": "id", "on_delete": None, "on_update": None,
         "constraint_id": 10},
        {"table_schema": "main", "table_name": "t",
         "constraint_name": "t_r_id_fkey", "column_name": "r",
         "ordinal_position": 1, "ref_schema": "main", "ref_table": "q",
         "ref_column": "id", "on_delete": None, "on_update": None,
         "constraint_id": 11},
    ]

    manifest = dialect_core.BaseDialect().build_catalog(rows)
    t = _node(manifest, "table.main.t")

    checks = field(t, "checks")
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    uks = field(t, "unique_keys")
    assert len(uks) == 2
    assert all(field(k, "name") == "t_a_b_c_key" for k in uks)
    assert sorted(list(field(k, "columns")) for k in uks) == sorted(
        [["a_b", "c"], ["a", "b_c"]]
    )

    fks = field(t, "foreign_keys")
    assert len(fks) == 2
    assert all(field(k, "name") == "t_r_id_fkey" for k in fks)
    assert sorted(field(k, "ref_unique_id") for k in fks) == [
        "table.main.p", "table.main.q"
    ]


def test_ac_dcore_018_missing_constraint_id_is_one_group():
    rows = _base_rows()
    rows["key_constraints"] = [
        _key_row("a_b", 1, with_id=False),
        _key_row("c", 2, with_id=False),
    ]

    manifest = dialect_core.BaseDialect().build_catalog(rows)
    t = _node(manifest, "table.main.t")

    uks = field(t, "unique_keys")
    assert len(uks) == 1
    assert field(uks[0], "name") == "t_a_b_c_key"
    assert list(field(uks[0], "columns")) == ["a_b", "c"]