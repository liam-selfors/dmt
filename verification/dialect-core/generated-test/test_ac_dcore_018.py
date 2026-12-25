# hotdocs-criterion: sha256:fa1f1e4a5ae429f874333ce694dbf6b0d29bbd107e80cfa73fa5d41ce22f9fbe
"""AC-DCORE-018: build_catalog keeps every constraint even when several share one name."""

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(schema, table, name, pos, data_type="INTEGER"):
    return {
        "table_schema": schema,
        "table_name": table,
        "column_name": name,
        "ordinal_position": pos,
        "data_type": data_type,
        "is_nullable": "YES",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def _table(schema, table):
    return {"table_schema": schema, "table_name": table, "comment": None}


def _check(expr):
    return {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_check",
        "check_clause": expr,
    }


def _key(col, pos, cid=None, with_id=True):
    row = {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_b_c_key",
        "constraint_type": "UNIQUE",
        "column_name": col,
        "ordinal_position": pos,
    }
    if with_id:
        row["constraint_id"] = cid
    return row


def _fk(cid, ref_table):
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
        "constraint_id": cid,
    }


def _base_rows():
    return {
        "tables": [_table("main", "t"), _table("main", "p"), _table("main", "q")],
        "columns": [
            _column("main", "t", "a_b", 1),
            _column("main", "t", "c", 2),
            _column("main", "t", "a", 3),
            _column("main", "t", "b_c", 4),
            _column("main", "t", "r", 5),
            _column("main", "p", "id", 1),
            _column("main", "q", "id", 1),
        ],
    }


def _table_node(catalog):
    nodes = field(catalog, "nodes")
    assert "table.main.t" in nodes
    return nodes["table.main.t"]


def test_constraints_sharing_a_name_are_all_kept():
    rows = _base_rows()
    rows["checks"] = [_check("a > 0"), _check("a < 9"), _check("a <> 5")]
    rows["key_constraints"] = [
        _key("a_b", 1, 6),
        _key("a", 1, 7),
        _key("c", 2, 6),
        _key("b_c", 2, 7),
    ]
    rows["foreign_keys"] = [_fk(10, "p"), _fk(11, "q")]

    catalog = dialect_core.BaseDialect().build_catalog(rows)
    node = _table_node(catalog)

    checks = list(field(node, "checks"))
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    uniques = list(field(node, "unique_keys"))
    assert len(uniques) == 2
    assert all(field(u, "name") == "t_a_b_c_key" for u in uniques)
    assert sorted(list(field(u, "columns")) for u in uniques) == sorted(
        [["a_b", "c"], ["a", "b_c"]]
    )

    fks = list(field(node, "foreign_keys"))
    assert len(fks) == 2
    assert all(field(f, "name") == "t_r_id_fkey" for f in fks)
    assert sorted(field(f, "ref_unique_id") for f in fks) == [
        "table.main.p",
        "table.main.q",
    ]
    for f in fks:
        assert list(field(f, "columns")) == ["r"]
        assert list(field(f, "referenced_columns")) == ["id"]


def test_rows_without_constraint_id_form_one_key():
    rows = _base_rows()
    rows["key_constraints"] = [
        _key("a_b", 1, with_id=False),
        _key("c", 2, with_id=False),
    ]

    catalog = dialect_core.BaseDialect().build_catalog(rows)
    node = _table_node(catalog)

    uniques = list(field(node, "unique_keys"))
    assert len(uniques) == 1
    assert field(uniques[0], "name") == "t_a_b_c_key"
    assert list(field(uniques[0], "columns")) == ["a_b", "c"]