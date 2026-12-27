# hotdocs-criterion: sha256:d4aec35a5249eb18770c89bebcfd55d6a2a6b9a1c09258fe7bd7e17cc8f40455
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(table, name, pos, data_type="INTEGER"):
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


def _base_rows():
    return {
        "tables": [
            {"table_schema": "main", "table_name": "t", "comment": None},
            {"table_schema": "main", "table_name": "p", "comment": None},
            {"table_schema": "main", "table_name": "q", "comment": None},
        ],
        "columns": [
            _column("t", "a_b", 1),
            _column("t", "c", 2),
            _column("t", "a", 3),
            _column("t", "b_c", 4),
            _column("t", "r", 5),
            _column("p", "id", 1),
            _column("q", "id", 1),
        ],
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
        "on_delete": None,
        "on_update": None,
        "constraint_id": constraint_id,
    }


def _check_row(clause):
    return {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_check",
        "check_clause": clause,
    }


def _table(catalog, unique_id):
    nodes = field(catalog, "nodes")
    assert unique_id in nodes
    return nodes[unique_id]


def test_ac_dcore_018_constraints_sharing_a_name_are_kept():
    rows = _base_rows()
    rows["checks"] = [
        _check_row("a > 0"),
        _check_row("a < 9"),
        _check_row("a <> 5"),
    ]
    rows["key_constraints"] = [
        _key_row("a_b", 1, 6),
        _key_row("a", 1, 7),
        _key_row("c", 2, 6),
        _key_row("b_c", 2, 7),
    ]
    rows["foreign_keys"] = [
        _fk_row(10, "p"),
        _fk_row(11, "q"),
    ]

    catalog = dialect_core.BaseDialect().build_catalog(rows)
    t = _table(catalog, "table.main.t")

    checks = list(field(t, "checks"))
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    uks = list(field(t, "unique_keys"))
    assert len(uks) == 2
    assert all(field(k, "name") == "t_a_b_c_key" for k in uks)
    got_cols = sorted(tuple(field(k, "columns")) for k in uks)
    assert got_cols == sorted([("a_b", "c"), ("a", "b_c")])

    fks = list(field(t, "foreign_keys"))
    assert len(fks) == 2
    assert all(field(f, "name") == "t_r_id_fkey" for f in fks)
    assert sorted(field(f, "ref_unique_id") for f in fks) == [
        "table.main.p",
        "table.main.q",
    ]
    for f in fks:
        assert list(field(f, "columns")) == ["r"]
        assert list(field(f, "referenced_columns")) == ["id"]


def test_ac_dcore_018_absent_constraint_id_groups_as_one_key():
    rows = _base_rows()
    rows["key_constraints"] = [
        _key_row("a_b", 1, with_id=False),
        _key_row("c", 2, with_id=False),
    ]

    catalog = dialect_core.BaseDialect().build_catalog(rows)
    t = _table(catalog, "table.main.t")

    uks = list(field(t, "unique_keys"))
    assert len(uks) == 1
    assert field(uks[0], "name") == "t_a_b_c_key"
    assert list(field(uks[0], "columns")) == ["a_b", "c"]