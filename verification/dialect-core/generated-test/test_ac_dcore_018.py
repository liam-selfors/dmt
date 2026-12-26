# hotdocs-criterion: sha256:bb4b0b52709958601aefee8ffe4af51853244d6525251d3e6632c01b57758a46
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
        "on_delete": "NO ACTION",
        "on_update": "NO ACTION",
        "constraint_id": constraint_id,
    }


def _check_row(expr):
    return {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_check",
        "check_clause": expr,
    }


def _base_rows():
    columns = [
        _column_row("t", "a_b", 1),
        _column_row("t", "c", 2),
        _column_row("t", "a", 3),
        _column_row("t", "b_c", 4),
        _column_row("t", "r", 5),
        _column_row("p", "id", 1),
        _column_row("q", "id", 1),
    ]
    return {
        "tables": [_table_row("t"), _table_row("p"), _table_row("q")],
        "columns": columns,
        "checks": [
            _check_row("a > 0"),
            _check_row("a < 9"),
            _check_row("a <> 5"),
        ],
        "foreign_keys": [_fk_row(10, "p"), _fk_row(11, "q")],
        "indexes": [],
    }


def _node(catalog, uid):
    nodes = field(catalog, "nodes")
    assert uid in nodes, sorted(nodes)
    return nodes[uid]


def test_constraints_sharing_a_name_are_kept_apart():
    rows = _base_rows()
    rows["key_constraints"] = [
        _key_row("a_b", 1, 6),
        _key_row("a", 1, 7),
        _key_row("c", 2, 6),
        _key_row("b_c", 2, 7),
    ]
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    node = _node(catalog, "table.main.t")

    checks = list(field(node, "checks"))
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    uks = list(field(node, "unique_keys"))
    assert len(uks) == 2
    assert [field(k, "name") for k in uks] == ["t_a_b_c_key"] * 2
    assert sorted(list(field(k, "columns")) for k in uks) == sorted(
        [["a_b", "c"], ["a", "b_c"]]
    )

    fks = list(field(node, "foreign_keys"))
    assert len(fks) == 2
    assert [field(f, "name") for f in fks] == ["t_r_id_fkey"] * 2
    assert sorted(field(f, "ref_unique_id") for f in fks) == [
        "table.main.p",
        "table.main.q",
    ]


def test_absent_constraint_id_groups_as_one_value():
    rows = _base_rows()
    rows["key_constraints"] = [
        _key_row("a_b", 1, with_id=False),
        _key_row("c", 2, with_id=False),
    ]
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    node = _node(catalog, "table.main.t")

    uks = list(field(node, "unique_keys"))
    assert len(uks) == 1
    assert field(uks[0], "name") == "t_a_b_c_key"
    assert list(field(uks[0], "columns")) == ["a_b", "c"]