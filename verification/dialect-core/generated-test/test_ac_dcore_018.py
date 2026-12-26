# hotdocs-criterion: sha256:9a0c0777a0ece5b9730096c6f55532c7dfb0e5670aa0ec7257cfd82a500d8959
"""AC-DCORE-018: build_catalog keeps every constraint even when several share a name (R-DCORE-011)."""

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _col(table, name, pos, data_type="INTEGER"):
    return {
        "table_schema": "main",
        "table_name": table,
        "column_name": name,
        "ordinal_position": pos,
        "data_type": data_type,
        "is_nullable": "YES",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def _tables_and_columns():
    tables = [
        {"table_schema": "main", "table_name": "t", "comment": None},
        {"table_schema": "main", "table_name": "p", "comment": None},
        {"table_schema": "main", "table_name": "q", "comment": None},
    ]
    columns = [
        _col("t", "a_b", 1),
        _col("t", "c", 2),
        _col("t", "a", 3),
        _col("t", "b_c", 4),
        _col("t", "r", 5),
        _col("p", "id", 1),
        _col("q", "id", 1),
    ]
    return tables, columns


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


def _check_row(expr):
    return {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_check",
        "check_clause": expr,
    }


def _fk_row(constraint_id, ref_table):
    return {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_r_id_fkey",
        "column_name": "r",
        "ordinal_position": 1,
        "ref_schema": "main",
        "ref_table": ref_table,
        "ref_column": "id",
        "on_delete": None,
        "on_update": None,
        "constraint_id": constraint_id,
    }


def _node(manifest, uid):
    nodes = field(manifest, "nodes")
    assert uid in nodes, sorted(nodes)
    return nodes[uid]


def test_same_named_constraints_are_all_kept():
    tables, columns = _tables_and_columns()
    rows = {
        "tables": tables,
        "columns": columns,
        "checks": [_check_row("a > 0"), _check_row("a < 9"), _check_row("a <> 5")],
        "key_constraints": [
            _key_row("a_b", 1, 6),
            _key_row("a", 1, 7),
            _key_row("c", 2, 6),
            _key_row("b_c", 2, 7),
        ],
        "foreign_keys": [_fk_row(10, "p"), _fk_row(11, "q")],
        "indexes": [],
    }
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    t = _node(catalog, "table.main.t")

    checks = field(t, "checks")
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    uks = field(t, "unique_keys")
    assert len(uks) == 2
    assert [field(k, "name") for k in uks] == ["t_a_b_c_key"] * 2
    assert sorted(list(field(k, "columns")) for k in uks) == sorted(
        [["a_b", "c"], ["a", "b_c"]]
    )

    fks = field(t, "foreign_keys")
    assert len(fks) == 2
    assert [field(f, "name") for f in fks] == ["t_r_id_fkey"] * 2
    assert sorted(field(f, "ref_unique_id") for f in fks) == [
        "table.main.p",
        "table.main.q",
    ]
    for f in fks:
        assert list(field(f, "columns")) == ["r"]
        assert list(field(f, "referenced_columns")) == ["id"]


def test_rows_without_constraint_id_form_one_key():
    tables, columns = _tables_and_columns()
    rows = {
        "tables": tables,
        "columns": columns,
        "key_constraints": [
            _key_row("a_b", 1, with_id=False),
            _key_row("c", 2, with_id=False),
        ],
    }
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    t = _node(catalog, "table.main.t")
    uks = field(t, "unique_keys")
    assert len(uks) == 1
    assert field(uks[0], "name") == "t_a_b_c_key"
    assert list(field(uks[0], "columns")) == ["a_b", "c"]